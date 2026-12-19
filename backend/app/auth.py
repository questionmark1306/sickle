import hashlib
import hmac
import os
import re
import secrets
from contextlib import contextmanager
from ipaddress import ip_address
from threading import BoundedSemaphore

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from redis.exceptions import RedisError

from app.credentials import Owner, derive_hash, read_owner
from app.db import connect


SESSION_COOKIE = "sickle_session"
SESSION_SECONDS = 12 * 60 * 60
ATTEMPT_WINDOW_SECONDS = 10 * 60
ATTEMPT_LIMIT = 8
SECURE_COOKIE = os.getenv("SICKLE_SECURE_COOKIE", "false").lower() == "true"
LOGIN_ERROR = "用户名或密码错误"
PASSWORD_FORMAT_ERROR = "当前密码不能为空，新密码须为 12 至 256 个字符"
VERIFICATION_SLOTS = BoundedSemaphore(2)

INCREMENT_ATTEMPTS = """
local wait = 0
for index, key in ipairs(KEYS) do
    local count = redis.call('INCR', key)
    if count == 1 then
        redis.call('EXPIRE', key, ARGV[1])
    end
    if count > tonumber(ARGV[index + 1]) then
        wait = math.max(wait, 1, redis.call('TTL', key))
    end
end
return wait
"""


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: SecretStr = Field(min_length=1, max_length=256)

    @field_validator("username", "password")
    @classmethod
    def check_utf8(cls, value):
        return valid_utf8(value)


class PasswordChangeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: SecretStr = Field(min_length=1, max_length=256)
    new_password: SecretStr = Field(min_length=12, max_length=256)

    @field_validator("current_password", "new_password")
    @classmethod
    def check_utf8(cls, value):
        return valid_utf8(value)


def valid_utf8(value):
    text = value.get_secret_value() if isinstance(value, SecretStr) else value
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("输入包含无效的 Unicode 字符") from None
    return value


@contextmanager
def session_store(request):
    try:
        yield request.app.state.redis
    except RedisError as error:
        raise HTTPException(status_code=503, detail="登录服务暂不可用") from error


@contextmanager
def credential_store():
    try:
        with connect() as db:
            yield db
    except psycopg.Error as error:
        raise HTTPException(status_code=503, detail="登录服务暂不可用") from error


def current_owner():
    with credential_store() as db:
        owner = read_owner(db)
    if owner is None:
        raise HTTPException(status_code=503, detail="登录服务暂不可用")
    return owner


@contextmanager
def verification_slot():
    if not VERIFICATION_SLOTS.acquire(blocking=False):
        raise HTTPException(status_code=503, detail="登录服务繁忙，请稍后再试", headers={"Retry-After": "2"})
    try:
        yield
    finally:
        VERIFICATION_SLOTS.release()


def require_same_origin_write(request: Request):
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    if request.headers.get("X-Sickle-Client") != "web" or request.headers.get("Sec-Fetch-Site") == "cross-site":
        raise HTTPException(status_code=403, detail="请求来源无效")


def token_key(token):
    if not token or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    digest = hashlib.sha256(token.encode("ascii")).hexdigest()
    return f"sickle:auth:session:{digest}"


def require_owner_session(request: Request) -> Owner:
    key = token_key(request.cookies.get(SESSION_COOKIE))
    if key:
        with session_store(request) as store:
            marker = store.get(key)
        if marker is not None:
            owner = current_owner()
            if hmac.compare_digest(marker, owner.session_marker):
                return owner
    raise HTTPException(status_code=401, detail="请先登录")


def require_session(request: Request) -> str:
    return require_owner_session(request).username


def client_address(request):
    # The gateway strips a caller's supplied header and sets this to the socket peer IP.
    client = request.headers.get("X-Sickle-Client-IP") or (request.client.host if request.client else "")
    try:
        address = ip_address(client)
        client = str(getattr(address, "ipv4_mapped", None) or address)
    except ValueError:
        client = "unknown"
    return client


def matches_owner(payload, owner):
    expected = derive_hash(payload.password.get_secret_value(), owner.salt)
    return hmac.compare_digest(expected, owner.password_hash) & hmac.compare_digest(
        payload.username.encode("utf-8"), owner.username.encode("ascii")
    )


def enforce_attempt_limit(request, message, limits):
    keys = list(limits)
    with session_store(request) as store:
        seconds = store.eval(INCREMENT_ATTEMPTS, len(keys), *keys, ATTEMPT_WINDOW_SECONDS, *limits.values())
    if seconds > 0:
        raise HTTPException(status_code=429, detail=message, headers={"Retry-After": str(seconds)})


def clear_session_cookie():
    reply = Response(status_code=204)
    reply.delete_cookie(SESSION_COOKIE, path="/", secure=SECURE_COOKIE, httponly=True, samesite="lax")
    return reply


auth_router = APIRouter(prefix="/api/auth", dependencies=[Depends(require_same_origin_write)])


@auth_router.post("/login", status_code=204)
def login(payload: LoginInput, request: Request):
    attempts = f"sickle:auth:attempts:{client_address(request)}"
    enforce_attempt_limit(request, "登录尝试次数过多，请稍后再试", {attempts: ATTEMPT_LIMIT})

    owner = current_owner()
    with verification_slot():
        matches = matches_owner(payload, owner)
    if not matches:
        raise HTTPException(status_code=401, detail=LOGIN_ERROR)

    token = secrets.token_urlsafe(32)
    previous = token_key(request.cookies.get(SESSION_COOKIE))
    with session_store(request) as store, store.pipeline() as transaction:
        transaction.set(token_key(token), owner.session_marker, ex=SESSION_SECONDS)
        transaction.delete(attempts)
        if previous:
            transaction.delete(previous)
        transaction.execute()

    reply = Response(status_code=204)
    reply.set_cookie(
        SESSION_COOKIE, token, max_age=SESSION_SECONDS, path="/", secure=SECURE_COOKIE,
        httponly=True, samesite="lax",
    )
    return reply


@auth_router.post("/logout", status_code=204)
def logout(request: Request):
    key = token_key(request.cookies.get(SESSION_COOKIE))
    if key:
        with session_store(request) as store:
            store.delete(key)
    return clear_session_cookie()


@auth_router.post("/password", status_code=204)
def change_password(payload: PasswordChangeInput, request: Request, owner: Owner = Depends(require_owner_session)):
    address = client_address(request)
    enforce_attempt_limit(
        request,
        "修改密码尝试次数过多，请稍后再试",
        {f"sickle:auth:change:ip:{address}": 5, f"sickle:auth:change:account:{owner.username}": 8},
    )
    current = payload.current_password.get_secret_value()
    new = payload.new_password.get_secret_value()
    with verification_slot():
        if not hmac.compare_digest(derive_hash(current, owner.salt), owner.password_hash):
            raise HTTPException(status_code=400, detail="当前密码错误")
        if hmac.compare_digest(current.encode("utf-8"), new.encode("utf-8")):
            raise HTTPException(status_code=422, detail="新密码须与当前密码不同")
        new_salt = secrets.token_bytes(16)
        new_hash = derive_hash(new, new_salt)

    with credential_store() as db:
        changed = db.execute(
            """
            UPDATE auth_owner SET salt = %s, password_hash = %s
             WHERE id = 1 AND salt = %s AND password_hash = %s
            """,
            (new_salt, new_hash, owner.salt, owner.password_hash),
        ).rowcount
        if not changed:
            raise HTTPException(status_code=409, detail="密码已在另一个会话中修改，请重新登录")
    # Fresh database credentials invalidate every old marker, even if Redis is unavailable.
    return clear_session_cookie()


@auth_router.get("/session")
def session(username: str = Depends(require_session)):
    return {"username": username}
