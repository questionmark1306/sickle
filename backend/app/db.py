import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app.credentials import seed_owner
from app.demo import seed_watchlist


MIGRATIONS = (
    "schema.sql",
    "paper_schema.sql",
    "theme_schema.sql",
    "flow_schema.sql",
    "auth_schema.sql",
    "market_scan_schema.sql",
)
SCHEMA_VERSION = len(MIGRATIONS)


def connect():
    return psycopg.connect(
        os.environ["DATABASE_URL"],
        row_factory=dict_row,
        connect_timeout=4,
        options="-c statement_timeout=15000",
    )


def initialize():
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(1157279690)")
        db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version integer PRIMARY KEY)")
        for version, filename in enumerate(MIGRATIONS, start=1):
            if db.execute("SELECT 1 FROM schema_migrations WHERE version = %s", (version,)).fetchone():
                continue

            schema = Path(__file__).with_name(filename).read_text(encoding="utf-8")
            db.execute(schema, prepare=False)
            if version == 1:
                seed_watchlist(db, with_demo=os.getenv("SICKLE_SEED_DEMO", "true").lower() == "true")
            if filename == "auth_schema.sql":
                seed_owner(db)
            db.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))
