from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.db import connect
from app.paper_calendar import fetch_session_calendar
from app.paper_quotes import fetch_paper_quotes
from app.paper_store import active_window, advance_run


SHANGHAI = ZoneInfo("Asia/Shanghai")


def sync_paper_run():
    with connect() as guard:
        guard.autocommit = True
        locked = guard.execute("SELECT pg_try_advisory_lock(1157279692) AS locked").fetchone()["locked"]
        if not locked:
            return {"state": "already_running"}
        window = active_window(guard)
        if window is None:
            return {"state": "no_active_run"}
        return synchronize(window)


def synchronize(window):
    history_start, signal_cutoff, symbols = window
    now = datetime.now(SHANGHAI)
    cutoff = now.date() if now.hour >= 18 else now.date() - timedelta(days=1)
    calendar = fetch_session_calendar(history_start, now.date() + timedelta(days=45), settled_through=cutoff)
    if calendar.latest_quote_date is None:
        return {"state": "waiting_for_calendar"}

    bars = {}
    reported = {}
    for symbol in symbols:
        quotes, suspended = fetch_paper_quotes(symbol, start_date=history_start, end_date=calendar.latest_quote_date)
        bars[symbol] = quotes
        reported[symbol] = {quote[0] for quote in quotes} | suspended

    # A missing bar alone cannot distinguish a suspension from delayed or incomplete data.
    verified_through = calendar.latest_quote_date
    missing_date = None
    missing_symbols = []
    signal_day = max((day for day in calendar.open_dates if day <= signal_cutoff), default=None)
    if signal_day is None:
        return {"state": "waiting_for_calendar"}
    for day in (day for day in calendar.open_dates if signal_day <= day <= verified_through):
        missing_symbols = [symbol for symbol in symbols if day not in reported[symbol]]
        if missing_symbols:
            missing_date = day
            verified_through = max((earlier for earlier in calendar.open_dates if earlier < day), default=None)
            break

    with connect() as db:
        result = advance_run(db, bars_by_symbol=bars, open_dates=calendar.open_dates, through=verified_through)
    return {
        "state": "waiting_for_quotes" if missing_date else "processed",
        "verified_through": verified_through.isoformat() if verified_through else None,
        "missing_date": missing_date.isoformat() if missing_date else None,
        "missing_symbols": missing_symbols,
        **result,
    }
