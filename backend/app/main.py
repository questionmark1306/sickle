from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from kombu.exceptions import OperationalError as BrokerError
from redis import Redis
from redis.exceptions import RedisError

from app.auth import LOGIN_ERROR, PASSWORD_FORMAT_ERROR, auth_router, require_same_origin_write, require_session
from app.csv_prices import parse_bars
from app.db import SCHEMA_VERSION, connect, initialize
from app.flow_api import router as flow_router
from app.market_api import router as market_router
from app.paper_api import router as paper_router
from app.repository import (
    BAOSTOCK_ENABLED,
    DECISIONS_SQL,
    get_data_status,
    get_decisions,
    get_watch,
    get_watchlist,
    lock_stock,
    write_bars,
)
from app.schemas import (
    Dashboard,
    DataStatus,
    Decision,
    DecisionInput,
    ImportResult,
    PriceHistory,
    PriceImport,
    Symbol,
    Watch,
    WatchInput,
)
from app.tasks import REDIS_URL, celery_app, check_data_coverage, refresh_market_data, update_flows, update_paper_trading
from app.theme_api import router as theme_router


redis = Redis.from_url(REDIS_URL, socket_connect_timeout=3, socket_timeout=3)


@asynccontextmanager
async def lifespan(app_instance):
    app_instance.state.redis = redis
    initialize()
    yield
    redis.close()


app = FastAPI(title="sickle API", version="1.0", lifespan=lifespan)
api = APIRouter(prefix="/api", dependencies=[Depends(require_session), Depends(require_same_origin_write)])


@app.middleware("http")
async def private_api_responses(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    if request.url.path.rstrip("/") == "/api/auth/login":
        return JSONResponse(status_code=401, content={"detail": LOGIN_ERROR})
    if request.url.path.rstrip("/") == "/api/auth/password":
        return JSONResponse(status_code=422, content={"detail": PASSWORD_FORMAT_ERROR})
    return await request_validation_exception_handler(request, error)


@app.get("/health", include_in_schema=False)
@api.get("/health")
def health():
    try:
        with connect() as db:
            if not db.execute("SELECT 1 FROM schema_migrations WHERE version = %s", (SCHEMA_VERSION,)).fetchone():
                raise HTTPException(status_code=503, detail="数据库迁移尚未完成")
            if not db.execute("SELECT 1 FROM auth_owner WHERE id = 1").fetchone():
                raise HTTPException(status_code=503, detail="登录服务尚未初始化")
        redis.ping()
    except (psycopg.Error, RedisError) as error:
        raise HTTPException(status_code=503, detail="数据库或队列不可用") from error
    return {"status": "ok"}


@api.get("/dashboard", response_model=Dashboard)
def dashboard():
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return {"watchlist": get_watchlist(db), "decisions": get_decisions(db, 200), "data": get_data_status(db)}


@api.get("/watchlist", response_model=list[Watch])
def watchlist():
    with connect() as db:
        return get_watchlist(db)


@api.post("/watchlist", response_model=Watch)
@api.put("/watchlist", response_model=Watch)
def upsert_watch(item: WatchInput):
    with connect() as db:
        db.execute(
            """
            INSERT INTO stocks (symbol, name, sector) VALUES (%s, %s, %s)
            ON CONFLICT (symbol) DO UPDATE SET name = EXCLUDED.name, sector = EXCLUDED.sector
            """,
            (item.symbol, item.name, item.sector),
        )
        db.execute(
            """
            INSERT INTO watchlist (symbol, note) VALUES (%s, %s)
            ON CONFLICT (symbol) DO UPDATE SET note = EXCLUDED.note
            """,
            (item.symbol, item.note),
        )
        return get_watch(db, item.symbol)


@api.delete("/watchlist/{symbol}", status_code=204)
def remove_watch(symbol: Symbol):
    with connect() as db:
        removed = db.execute("DELETE FROM watchlist WHERE symbol = %s", (symbol,)).rowcount
        if not removed:
            raise HTTPException(status_code=404, detail="自选股不存在")
    return Response(status_code=204)


@api.post("/prices/import", response_model=ImportResult)
def import_prices(payload: PriceImport):
    try:
        bars = parse_bars(payload.csv)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    with connect() as db:
        if not lock_stock(db, payload.symbol):
            raise HTTPException(status_code=404, detail="请先添加该证券到自选股")
        write_bars(db, payload.symbol, ((day, *values) for day, values in sorted(bars.items())), "csv")
        latest = db.execute(
            "SELECT MAX(trade_date) AS date FROM price_bars WHERE symbol = %s",
            (payload.symbol,),
        ).fetchone()["date"]
    return {"symbol": payload.symbol, "imported": len(bars), "latest_date": latest, "source": "csv"}


@api.get("/prices/{symbol}", response_model=PriceHistory)
def price_history(symbol: Symbol, limit: Annotated[int, Query(ge=1, le=1000)] = 120):
    with connect() as db:
        rows = db.execute(
            """
            SELECT trade_date AS date, open, high, low, close, volume, source
              FROM price_bars
             WHERE symbol = %s
             ORDER BY trade_date DESC LIMIT %s
            """,
            (symbol, limit),
        ).fetchall()
    latest = rows[0] if rows else None
    return {
        "symbol": symbol,
        "source": latest["source"] if latest else None,
        "bars": list(reversed(rows)),
        "latest_date": latest["date"] if latest else None,
    }


@api.get("/decisions", response_model=list[Decision])
def decisions(limit: Annotated[int, Query(ge=1, le=1000)] = 200):
    with connect() as db:
        return get_decisions(db, limit)


@api.post("/decisions", response_model=Decision, status_code=201)
def create_decision(item: DecisionInput):
    with connect() as db:
        stock = db.execute("SELECT 1 FROM stocks WHERE symbol = %s", (item.symbol,)).fetchone()
        if not stock:
            raise HTTPException(status_code=404, detail="请先添加该证券到自选股")
        created_id = db.execute(
            """
            INSERT INTO decisions (symbol, action, thesis, decision_date, price)
            VALUES (%s, %s, %s, %s, %s) RETURNING id
            """,
            (item.symbol, item.action, item.thesis, item.decision_date, item.price),
        ).fetchone()["id"]
        return db.execute(f"{DECISIONS_SQL} WHERE decisions.id = %s", (created_id,)).fetchone()


@api.delete("/decisions/{decision_id}", status_code=204)
def remove_decision(decision_id: Annotated[int, Path(ge=1, le=9_223_372_036_854_775_807)]):
    with connect() as db:
        removed = db.execute("DELETE FROM decisions WHERE id = %s", (decision_id,)).rowcount
        if not removed:
            raise HTTPException(status_code=404, detail="决策记录不存在")
    return Response(status_code=204)


@api.get("/data/status", response_model=DataStatus)
def data_status():
    with connect() as db:
        return get_data_status(db)


def enqueue(task):
    try:
        job = task.apply_async(retry=False)
    except (BrokerError, RedisError) as error:
        raise HTTPException(status_code=503, detail="任务队列暂时不可用") from error
    return {"id": job.id, "status": "PENDING"}


@api.post("/data/check", status_code=202)
def enqueue_coverage_check():
    return enqueue(check_data_coverage)


@api.post("/data/refresh", status_code=202)
def enqueue_market_refresh():
    if not BAOSTOCK_ENABLED:
        raise HTTPException(status_code=409, detail="BaoStock 行情同步未启用")
    return enqueue(refresh_market_data)


@api.post("/paper/update", status_code=202)
def enqueue_paper_update():
    return enqueue(update_paper_trading)


@api.post("/flows/update", status_code=202)
def enqueue_flow_update():
    return enqueue(update_flows)


@api.get("/data/check/{task_id}")
def task_status(task_id: UUID):
    try:
        job = celery_app.backend.get_task_meta(str(task_id))
    except RedisError as error:
        raise HTTPException(status_code=503, detail="暂时无法查询任务进度") from error
    result = job["result"] if job["status"] == "SUCCESS" else None
    return {"id": str(task_id), "status": job["status"], "result": result}


app.include_router(auth_router)
api.include_router(flow_router)
api.include_router(market_router)
api.include_router(paper_router)
api.include_router(theme_router)
app.include_router(api)
