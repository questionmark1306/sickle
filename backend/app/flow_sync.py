from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.db import connect
from app.flow_feed import fetch_turnover
from app.market_feed import MarketFeedError, supports_market_feed
from app.repository import BAOSTOCK_ENABLED


TARGETS_SQL = "SELECT symbol FROM watchlist UNION SELECT symbol FROM theme_members ORDER BY symbol"


def sync_flows():
    if not BAOSTOCK_ENABLED:
        return result("disabled")

    with connect() as db:
        db.autocommit = True
        if not db.execute("SELECT pg_try_advisory_lock(1157279693) AS locked").fetchone()["locked"]:
            return result("already_running")

        targets = [row for row in db.execute(TARGETS_SQL) if supports_market_feed(row["symbol"])]
        if not targets:
            return result("no_symbols")

        now = datetime.now(ZoneInfo("Asia/Shanghai"))
        cutoff = now.date() - timedelta(days=now.hour < 18)
        synced = 0
        errors = []
        for target in targets:
            symbol = target["symbol"]
            # Requery a full baseline so missing older bars and source revisions can be repaired.
            try:
                rows = fetch_turnover(symbol, cutoff - timedelta(days=100), cutoff)
            except MarketFeedError as error:
                errors.append({"symbol": symbol, "message": str(error)})
                continue
            with db.transaction(), db.cursor() as cursor:
                cursor.executemany(
                    """
                    INSERT INTO flow_day_bars (symbol, trade_date, amount, turnover_rate, change_pct, volume)
                    VALUES (%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (symbol,trade_date) DO UPDATE SET amount=EXCLUDED.amount,
                        turnover_rate=EXCLUDED.turnover_rate, change_pct=EXCLUDED.change_pct, volume=EXCLUDED.volume
                    """,
                    [(symbol, *row) for row in rows],
                )
            synced += 1

        latest = db.execute("SELECT max(trade_date) AS day FROM flow_day_bars WHERE symbol = ANY(%s)",
                            ([target["symbol"] for target in targets],)).fetchone()["day"]
        return result("processed", synced, errors, latest)


def result(state, synced=0, errors=(), latest=None):
    return {"state": state, "synced_count": synced, "failed_count": len(errors), "errors": list(errors),
            "latest_date": latest.isoformat() if latest else None}
