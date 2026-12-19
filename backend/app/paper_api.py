import logging

from fastapi import APIRouter
from kombu.exceptions import OperationalError as BrokerError
from redis.exceptions import RedisError

from app.db import connect
from app.paper_store import get_run, start_run


router = APIRouter(prefix="/paper")
logger = logging.getLogger(__name__)


@router.get("")
def paper_status():
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return {"run": get_run(db)}


@router.post("/start")
def paper_start():
    with connect() as db:
        created = start_run(db)
        db.execute("SELECT id FROM paper_run WHERE id = 1 FOR SHARE")
        result = {"run": get_run(db)}
    if created:
        from app.tasks import update_paper_trading

        try:
            update_paper_trading.apply_async(retry=False)
        except (BrokerError, RedisError):
            logger.warning("Paper trading activated and awaiting the next market data sync")
    return result
