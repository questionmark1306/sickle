import os


BAOSTOCK_ENABLED = os.getenv("SICKLE_BAOSTOCK", "true").lower() == "true"


WATCHLIST_SQL = """
    SELECT stocks.symbol, stocks.name, stocks.sector, watchlist.note,
           latest.close AS last_close, latest.trade_date AS last_date, latest.source,
           ROUND(100 * (latest.close - previous.close) / previous.close, 2) AS change_pct
      FROM watchlist
      JOIN stocks USING (symbol)
      LEFT JOIN LATERAL (
          SELECT close, trade_date, source
            FROM price_bars
           WHERE symbol = stocks.symbol
           ORDER BY trade_date DESC LIMIT 1
      ) latest ON true
      LEFT JOIN LATERAL (
          SELECT close
            FROM price_bars
           WHERE symbol = stocks.symbol AND trade_date < latest.trade_date AND source = latest.source
           ORDER BY trade_date DESC LIMIT 1
      ) previous ON true
"""

DECISIONS_SQL = """
    SELECT decisions.id, decisions.symbol, stocks.name, decisions.action, decisions.thesis,
           decisions.decision_date, decisions.price, decisions.created_at
      FROM decisions
      JOIN stocks USING (symbol)
"""


def get_watchlist(db):
    return db.execute(f"{WATCHLIST_SQL} ORDER BY watchlist.added_at, stocks.symbol").fetchall()


def get_watch(db, symbol):
    return db.execute(f"{WATCHLIST_SQL} WHERE stocks.symbol = %s", (symbol,)).fetchone()


def get_decisions(db, limit):
    return db.execute(
        f"{DECISIONS_SQL} ORDER BY decisions.decision_date DESC, decisions.id DESC LIMIT %s",
        (limit,),
    ).fetchall()


def get_data_status(db):
    return db.execute(
        """
        SELECT COUNT(*) AS watchlist_count,
               COUNT(*) FILTER (WHERE latest.source = 'csv') AS csv_count,
               COUNT(*) FILTER (WHERE latest.source = 'demo') AS demo_count,
               COUNT(*) FILTER (WHERE latest.source = 'baostock') AS baostock_count,
               COUNT(*) FILTER (WHERE latest.source IS NULL) AS missing_count,
               MAX(latest.trade_date) AS latest_date,
               MAX(latest.trade_date) FILTER (WHERE latest.source = 'csv') AS latest_csv_date,
               MAX(latest.trade_date) FILTER (WHERE latest.source = 'baostock') AS latest_baostock_date,
               (SELECT checked_at FROM data_checks ORDER BY checked_at DESC LIMIT 1) AS last_check_at,
               (SELECT checked_at FROM data_checks WHERE kind = 'sync' ORDER BY checked_at DESC LIMIT 1) AS last_sync_at,
               %s::boolean AS baostock_enabled
          FROM watchlist
          LEFT JOIN LATERAL (
              SELECT source, trade_date
                FROM price_bars
               WHERE price_bars.symbol = watchlist.symbol
               ORDER BY trade_date DESC LIMIT 1
          ) latest ON true
        """,
        (BAOSTOCK_ENABLED,),
    ).fetchone()


def lock_stock(db, symbol):
    return db.execute("SELECT 1 FROM stocks WHERE symbol = %s FOR UPDATE", (symbol,)).fetchone() is not None


def write_bars(db, symbol, bars, source):
    # Callers hold the stock row lock until the replacement/upsert commits.
    db.execute("DELETE FROM price_bars WHERE symbol = %s AND source <> %s", (symbol, source))
    with db.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO price_bars (symbol, trade_date, open, high, low, close, volume, source)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (symbol, trade_date) DO UPDATE
            SET open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
                close = EXCLUDED.close, volume = EXCLUDED.volume
            """,
            ((symbol, *bar, source) for bar in bars),
        )
