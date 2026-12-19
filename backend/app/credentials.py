import hashlib
import re
from dataclasses import dataclass
from pathlib import Path


OWNER_FILE = Path("/run/sickle-auth/owner")


@dataclass(frozen=True, repr=False)
class Owner:
    username: str
    salt: bytes
    password_hash: bytes

    @property
    def session_marker(self):
        record = f"{self.username}:{self.salt.hex()}:{self.password_hash.hex()}"
        return hashlib.sha256(record.encode("ascii")).digest()


def load_bootstrap_owner(path: Path = OWNER_FILE) -> Owner:
    try:
        username, salt, password_hash = path.read_text(encoding="ascii").strip().split(":")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", username):
            raise ValueError
        if not re.fullmatch(r"[0-9a-f]{32}", salt) or not re.fullmatch(r"[0-9a-f]{64}", password_hash):
            raise ValueError
    except (OSError, ValueError):
        raise RuntimeError("Cannot read a valid sickle owner bootstrap file") from None
    return Owner(username, bytes.fromhex(salt), bytes.fromhex(password_hash))


def seed_owner(db):
    if db.execute("SELECT 1 FROM auth_owner WHERE id = 1").fetchone():
        return
    owner = load_bootstrap_owner()
    db.execute(
        """
        INSERT INTO auth_owner (id, username, salt, password_hash) VALUES (1, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (owner.username, owner.salt, owner.password_hash),
    )


def read_owner(db):
    row = db.execute("SELECT username, salt, password_hash FROM auth_owner WHERE id = 1").fetchone()
    return Owner(**row) if row else None


def derive_hash(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**16, r=8, p=2, maxmem=128 * 1024**2, dklen=32)
