import os
from datetime import timedelta

from celery import Celery
from celery.schedules import crontab
from psycopg import OperationalError

from app.db import connect
from app.flow_sync import sync_flows
from app.market_feed import LOOKBACK_DAYS, MarketFeedError, fetch_market_bars, supports_market_feed
from app.paper_calendar import PaperCalendarError
from app.paper_sync import sync_paper_run
from app.repository import BAOSTOCK_ENABLED, get_data_status, get_watchlist, lock_stock, write_bars
from app.schemas import DataStatus, market_today


REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

celery_app = Celery("sickle", broker=REDIS_URL, backend=REDIS_URL)
celery_app.conf.update(
    timezone="Asia/Shanghai",
    task_track_started=True,
    result_expires=86_400,
    broker_connection_retry_on_startup=True,
    broker_connection_timeout=3,
    broker_transport_options={"socket_connect_timeout": 3, "socket_timeout": 3},
    redis_socket_connect_timeout=3,
    redis_socket_timeout=3,
    accept_content=["json"],
    beat_schedule={
        "a-share-close-coverage": {
            "task": "sickle.refresh_market_data" if BAOSTOCK_ENABLED else "sickle.check_data_coverage",
            "schedule": crontab(hour=18, minute=0, day_of_week="mon-fri"),
        },
        "paper-trading-after-close": {
            "task": "sickle.update_paper_trading",
            "schedule": crontab(hour="18,20", minute=30, day_of_week="mon-fri"),
        },
        "flow-activity-after-close": {
            "task": "sickle.update_flows",
            "schedule": crontab(hour="18,20", minute=15, day_of_week="mon-fri"),
        },
    },
)


@celery_app.task(
    name="sickle.update_paper_trading",
    autoretry_for=(OperationalError, MarketFeedError, PaperCalendarError),
    retry_backoff=60,
    retry_jitter=False,
    max_retries=2,
    acks_late=True,
)
def update_paper_trading():
    return sync_paper_run()


@celery_app.task(name="sickle.update_flows", autoretry_for=(OperationalError,), retry_backoff=60, max_retries=2, acks_late=True)
def update_flows():
    return sync_flows()


@celery_app.task(
    bind=True,
    name="sickle.check_data_coverage",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    max_retries=2,
)
def check_data_coverage(self):
    with connect() as db:
        return record_check(db, self.request.id, "coverage")


def record_check(db, task_id, kind):
    db.execute(
        "INSERT INTO data_checks (id, kind) VALUES (%s, %s) ON CONFLICT (id) DO NOTHING",
        (task_id, kind),
    )
    return DataStatus.model_validate(get_data_status(db)).model_dump(mode="json")


@celery_app.task(bind=True, name="sickle.refresh_market_data")
def refresh_market_data(self):
    with connect() as db:
        db.autocommit = True
        # A session lock coalesces manual and scheduled jobs without a long data transaction.
        acquired = db.execute("SELECT pg_try_advisory_lock(1157279691) AS acquired").fetchone()["acquired"]
        if not acquired:
            return market_result(get_data_status(db), already_running=True)
        if not BAOSTOCK_ENABLED:
            return market_result(record_check(db, self.request.id, "coverage"))

        synced = skipped = 0
        failures = []
        earliest_refresh = market_today() - timedelta(days=LOOKBACK_DAYS)
        for watched in get_watchlist(db):
            symbol = watched["symbol"]
            source = watched["source"]
            if source == "csv" or not supports_market_feed(symbol):
                skipped += 1
                continue
            start_date = None
            if source == "baostock":
                start_date = max(earliest_refresh, watched["last_date"] - timedelta(days=14))
            try:
                bars = fetch_market_bars(symbol, start_date=start_date)
            except MarketFeedError as error:
                failures.append({"symbol": symbol, "message": str(error)})
                continue

            if save_market_bars(db, symbol, bars):
                synced += 1
            else:
                skipped += 1

        kind = "sync" if synced else "coverage"
        with db.transaction():
            result = record_check(db, self.request.id, kind)
        return market_result(result, synced=synced, skipped=skipped, failures=failures)


def save_market_bars(db, symbol, bars):
    if not bars:
        return False
    with db.transaction():
        if not lock_stock(db, symbol):
            return False
        watched = db.execute("SELECT 1 FROM watchlist WHERE symbol = %s", (symbol,)).fetchone()
        imported = db.execute("SELECT 1 FROM price_bars WHERE symbol = %s AND source = 'csv' LIMIT 1", (symbol,)).fetchone()
        if not watched or imported:
            return False
        write_bars(db, symbol, bars, "baostock")
    return True


def market_result(status, *, synced=0, skipped=0, failures=(), already_running=False):
    return {
        **DataStatus.model_validate(status).model_dump(mode="json"),
        "synced_count": synced,
        "skipped_count": skipped,
        "failed_count": len(failures),
        "errors": list(failures),
        "already_running": already_running,
    }
