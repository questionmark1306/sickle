from dataclasses import asdict
from datetime import timedelta
from decimal import Decimal

from app.paper_engine import (
    INITIAL_CASH,
    MAX_POSITIONS,
    SYMBOLS,
    TARGET_SESSIONS,
    Entry,
    Event,
    Portfolio,
    Position,
    Quotes,
    money,
    prepare_entries,
    registration_dates,
    trade_session,
)


def start_run(db):
    now = db.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    today, signal_cutoff, earliest = registration_dates(now)
    created = db.execute(
        """
        INSERT INTO paper_run (id, status, created_at, earliest_session, signal_cutoff, initial_cash, cash)
        VALUES (1, 'scheduled', %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING RETURNING id
        """,
        (now, earliest, signal_cutoff, INITIAL_CASH, INITIAL_CASH),
    ).fetchone()
    if created:
        reason = f"模拟已登记，信号参考日不晚于 {signal_cutoff}，首次允许成交日不早于 {earliest}。等待交易日历与已结算行情。"
        save_events(db, [Event(today, "session", reason)])
    return created is not None


def active_window(db):
    run = db.execute("SELECT signal_cutoff FROM paper_run WHERE id = 1 AND status <> 'completed'").fetchone()
    if run is None:
        return None
    cutoff = run["signal_cutoff"]
    return cutoff - timedelta(days=365), cutoff, list(SYMBOLS)


def load_positions(db):
    rows = db.execute(
        """
        SELECT symbol, shares, entry_price, entry_date, entry_fees, last_price, pending_exit
          FROM paper_positions WHERE run_id = 1 ORDER BY symbol
        """
    ).fetchall()
    return {row["symbol"]: Position(**row) for row in rows}


def load_entries(db, signal_day):
    return db.execute(
        """
        SELECT symbol, signal_date, shares FROM paper_entry_orders
         WHERE run_id = 1 AND signal_date = %s ORDER BY rank
        """,
        (signal_day,),
    ).fetchall()


def get_run(db):
    run = db.execute("SELECT * FROM paper_run WHERE id = 1").fetchone()
    if run is None:
        return None

    positions = load_positions(db)
    portfolio = Portfolio(run["cash"], positions)
    positions_json = [position_record(position) for position in positions.values()]
    pending_entries = []
    if run["sessions_elapsed"] < TARGET_SESSIONS - 1:
        signal_day = run["latest_session"] or run["signal_session"]
        if signal_day:
            pending_entries = load_entries(db, signal_day)

    results = db.execute(
        """
        SELECT COUNT(*) AS closed_trades, COUNT(*) FILTER (WHERE realized_pnl > 0) AS winning_trades,
               COALESCE(SUM(realized_pnl), 0) AS realized_pnl
          FROM paper_events WHERE run_id = 1 AND kind = 'sell'
        """
    ).fetchone()
    equity_history = db.execute(
        "SELECT date, equity, cash, market_value FROM paper_equity WHERE run_id = 1 ORDER BY date"
    ).fetchall()
    events = db.execute(
        """
        SELECT id, date, symbol, kind, reason, shares, price, fees, realized_pnl
          FROM paper_events WHERE run_id = 1 ORDER BY id DESC LIMIT 400
        """
    ).fetchall()

    closed = results["closed_trades"]
    winning = results["winning_trades"]
    equity = portfolio.cash + portfolio.market_value
    pnl = equity - run["initial_cash"]
    return {
        **run,
        "target_sessions": TARGET_SESSIONS,
        "equity": equity,
        "pnl": pnl,
        "pnl_pct": money(pnl * 100 / run["initial_cash"]),
        **results,
        "unrealized_pnl": sum((position.unrealized_pnl for position in positions.values()), Decimal(0)),
        "win_rate": money(Decimal(winning * 100) / closed) if closed else None,
        "symbols": SYMBOLS,
        "positions": positions_json,
        "pending_entries": pending_entries,
        "pending_label": pending_label(run, pending_entries),
        "equity_history": equity_history,
        "events": events,
    }


def pending_label(run, entries):
    if run["status"] == "completed":
        return "模拟已结算"
    if run["status"] == "liquidating":
        return "周期已结束，剩余持仓等待下一可成交交易日开盘清仓"
    if run["sessions_elapsed"] >= TARGET_SESSIONS - 1:
        return "建仓期已结束，剩余持仓按退出规则或第 20 个交易日收盘清仓"
    if entries:
        return f"{len(entries)} 笔模拟买入等待下一计划交易日开盘"
    if run["signal_session"] is None:
        return "等待登记参考日的已结算行情"
    return "本期没有待成交买单，下一已结算交易日重新评估未买入股票"


def position_record(position):
    record = asdict(position)
    record.pop("entry_fees")
    record["market_value"] = position.market_value
    record["unrealized_pnl"] = position.unrealized_pnl
    return record


def save_events(db, events):
    if events:
        with db.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO paper_events (run_id, date, symbol, kind, reason, shares, price, fees, realized_pnl)
                VALUES (1, %(date)s, %(symbol)s, %(kind)s, %(reason)s, %(shares)s, %(price)s, %(fees)s, %(realized_pnl)s)
                """,
                map(asdict, events),
            )


def save_entries(db, entries, signal_day):
    if entries:
        with db.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO paper_entry_orders (run_id, signal_date, symbol, shares, rank) VALUES (1, %s, %s, %s, %s)
                """,
                ((signal_day, order.symbol, order.shares, rank) for rank, order in enumerate(entries, start=1)),
            )


def update_portfolio(db, portfolio):
    db.execute("DELETE FROM paper_positions WHERE run_id = 1")
    with db.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO paper_positions (run_id, symbol, shares, entry_price, entry_date, entry_fees, last_price, pending_exit)
            VALUES (1, %(symbol)s, %(shares)s, %(entry_price)s, %(entry_date)s, %(entry_fees)s, %(last_price)s, %(pending_exit)s)
            """,
            (asdict(position) for position in portfolio.positions.values()),
        )


def prepare_first_entries(db, run, quotes, calendar, through):
    signal_day = max((day for day in calendar if day <= run["signal_cutoff"]), default=None)
    if signal_day is None or signal_day > through:
        return None

    entries, events = prepare_entries(quotes, signal_day, entered=set(), slots=MAX_POSITIONS)
    save_entries(db, entries, signal_day)
    save_events(db, events)
    db.execute("UPDATE paper_run SET signal_session = %s WHERE id = 1", (signal_day,))
    return signal_day


def advance_run(db, *, bars_by_symbol, open_dates, through):
    """Prepare and advance the registered run inside the caller's database transaction."""
    run = db.execute("SELECT * FROM paper_run WHERE id = 1 FOR UPDATE").fetchone()
    if run is None or run["status"] == "completed" or through is None:
        return {"processed": 0, "status": run["status"] if run else None}

    calendar = sorted(set(open_dates))
    quotes = Quotes(bars_by_symbol, {day for day in calendar if day <= through})
    previous_day = run["latest_session"]
    upcoming = [
        day for day in calendar
        if run["earliest_session"] <= day and (previous_day is None or previous_day < day)
    ]
    next_session = upcoming[0] if upcoming else None
    if next_session != run["next_session"]:
        db.execute("UPDATE paper_run SET next_session = %s WHERE id = 1", (next_session,))

    signal_day = run["signal_session"]
    if signal_day is None:
        signal_day = prepare_first_entries(db, run, quotes, calendar, through)
        if signal_day is None:
            return {"processed": 0, "status": "scheduled"}

    days = [day for day in upcoming if day <= through]
    status = run["status"]
    sessions = run["sessions_elapsed"]
    if not days:
        return {"processed": 0, "status": status}

    portfolio = Portfolio(run["cash"], load_positions(db))
    entered = {row["symbol"] for row in db.execute(
        "SELECT symbol FROM paper_events WHERE run_id = 1 AND kind = 'buy'"
    )}
    processed = 0
    for day in days:
        sessions = min(TARGET_SESSIONS, sessions + 1)
        planned = load_entries(db, previous_day or signal_day) if sessions < TARGET_SESSIONS else []
        entries = [Entry(order["symbol"], order["shares"]) for order in planned]
        status = trade_session(portfolio, entries, quotes, day, sessions)
        entered.update(portfolio.positions)
        if sessions < TARGET_SESSIONS - 1:
            next_entries, signals = prepare_entries(quotes, day, entered=entered, slots=MAX_POSITIONS - len(portfolio.positions))
            save_entries(db, next_entries, day)
            portfolio.events.extend(signals)

        record_session(db, portfolio, day, sessions, status)
        previous_day = day
        processed += 1
        if status == "completed":
            break

    update_portfolio(db, portfolio)
    next_session = next((day for day in upcoming if day > previous_day), None) if status != "completed" else None
    db.execute(
        """
        UPDATE paper_run SET status = %s, latest_session = %s, sessions_elapsed = %s, cash = %s, next_session = %s
         WHERE id = 1
        """,
        (status, previous_day, sessions, portfolio.cash, next_session),
    )
    return {"processed": processed, "status": status}


def record_session(db, portfolio, day, sessions, status):
    if status == "active":
        summary = f"完成第 {sessions} / {TARGET_SESSIONS} 个交易日，持仓 {len(portfolio.positions)} 只"
    elif status == "completed":
        summary = "模拟周期已结算，账户已无持仓"
    else:
        summary = f"20 个交易日已结束，剩余 {len(portfolio.positions)} 只待清仓"
    portfolio.events.append(Event(day, "session", summary))
    save_events(db, portfolio.events)
    portfolio.events.clear()
    market_value = portfolio.market_value
    db.execute(
        "INSERT INTO paper_equity (run_id, date, cash, market_value, equity) VALUES (1, %s, %s, %s, %s)",
        (day, portfolio.cash, market_value, portfolio.cash + market_value),
    )
