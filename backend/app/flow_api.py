from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.db import connect
from app.flow_import import parse_net_csv


BASELINE_SESSIONS = 20
AMOUNT_RATIO_THRESHOLD = Decimal("1.5")
UNIVERSE_SQL = """
    SELECT symbol FROM watchlist UNION SELECT symbol FROM theme_members
"""
STOCKS_SQL = f"""
    WITH universe AS ({UNIVERSE_SQL})
    SELECT stocks.symbol, stocks.name, stocks.sector,
           (watchlist.symbol IS NOT NULL) AS watched,
           bar.trade_date, bar.amount, bar.volume, bar.turnover_rate, bar.change_pct,
           baseline.average_amount, baseline.baseline_days,
           vendor.trade_date AS vendor_date, vendor.source AS vendor_source, vendor.net_amount,
           vendor.main_net_amount, vendor.imported_at AS vendor_imported_at
      FROM universe
      JOIN stocks USING (symbol)
      LEFT JOIN watchlist USING (symbol)
      LEFT JOIN LATERAL (
          SELECT trade_date, amount, volume, turnover_rate, change_pct
            FROM flow_day_bars
           WHERE symbol = stocks.symbol
           ORDER BY trade_date DESC LIMIT 1
      ) bar ON true
      LEFT JOIN LATERAL (
          SELECT AVG(prior.amount) AS average_amount, COUNT(*) AS baseline_days
            FROM (
                SELECT amount FROM flow_day_bars
                 WHERE symbol = stocks.symbol AND trade_date < bar.trade_date AND volume > 0 AND amount > 0
                 ORDER BY trade_date DESC LIMIT %s
            ) prior
      ) baseline ON true
      LEFT JOIN LATERAL (
          SELECT trade_date, source, net_amount, main_net_amount, imported_at
            FROM flow_net_daily
           WHERE symbol = stocks.symbol
           ORDER BY trade_date DESC, imported_at DESC, source LIMIT 1
      ) vendor ON true
     ORDER BY (watchlist.symbol IS NOT NULL) DESC, stocks.symbol
"""


class VendorFlow(BaseModel):
    trade_date: date
    source: str
    net_amount: float
    main_net_amount: float | None
    imported_at: datetime


class StockFlow(BaseModel):
    symbol: str
    name: str
    sector: str
    watched: bool
    trade_date: date | None
    source: Literal["baostock"] | None
    amount: float | None
    volume: int | None
    turnover_rate: float | None
    change_pct: float | None
    average_amount_20: float | None
    amount_ratio: float | None
    baseline_days: int
    signal: Literal["放量上涨", "放量下跌", "放量平收", "正常"] | None
    is_stale: bool
    net_flow: VendorFlow | None


class ThemeFlow(BaseModel):
    id: int
    name: str
    member_count: int
    member_symbols: list[str]
    coverage_count: int
    as_of: date | None
    amount: float | None
    up_amount: float | None
    down_amount: float | None
    flat_amount: float | None
    unclassified_amount: float | None


class FlowSnapshot(BaseModel):
    as_of: date | None
    source: Literal["baostock"]
    stock_count: int
    coverage_count: int
    stocks: list[StockFlow]
    themes: list[ThemeFlow]


class FlowImport(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    source: str = Field(min_length=1, max_length=80)
    csv: str = Field(min_length=1, max_length=1_000_000)


class ImportResult(BaseModel):
    source: str
    imported: int
    latest_date: date


def activity_signal(ratio, change_pct):
    if ratio is None or change_pct is None:
        return None
    if ratio < AMOUNT_RATIO_THRESHOLD:
        return "正常"
    if change_pct > 0:
        return "放量上涨"
    return "放量下跌" if change_pct < 0 else "放量平收"


def stock_record(row, as_of):
    day = row["trade_date"]
    baseline = row["average_amount"] if row["baseline_days"] == BASELINE_SESSIONS else None
    ratio = row["amount"] / baseline if baseline else None
    vendor = None
    if row["vendor_date"]:
        vendor = {
            "trade_date": row["vendor_date"],
            "source": row["vendor_source"],
            "net_amount": row["net_amount"],
            "main_net_amount": row["main_net_amount"],
            "imported_at": row["vendor_imported_at"],
        }
    return {
        **row,
        "source": "baostock" if day else None,
        "average_amount_20": baseline,
        "amount_ratio": ratio,
        "signal": activity_signal(ratio, row["change_pct"]),
        "is_stale": day is not None and day != as_of,
        "net_flow": vendor,
    }


def direction(change_pct):
    if change_pct is None:
        return "unclassified_amount"
    if change_pct == 0:
        return "flat_amount"
    return "up_amount" if change_pct > 0 else "down_amount"


def theme_record(theme, stocks, as_of):
    members = theme["member_symbols"]
    coverage = [stocks[symbol] for symbol in members if as_of is not None and stocks[symbol]["trade_date"] == as_of]
    totals = {key: Decimal(0) for key in ("up_amount", "down_amount", "flat_amount", "unclassified_amount")}
    for stock in coverage:
        totals[direction(stock["change_pct"])] += stock["amount"]
    return {
        **theme,
        "as_of": as_of,
        "member_count": len(members),
        "coverage_count": len(coverage),
        "amount": sum(totals.values()) if coverage else None,
        **(totals if coverage else dict.fromkeys(totals)),
    }


router = APIRouter(prefix="/flows", tags=["flows"])


@router.get("", response_model=FlowSnapshot)
def flows():
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        rows = db.execute(STOCKS_SQL, (BASELINE_SESSIONS,)).fetchall()
        themes = db.execute(
            """
            SELECT themes.id, themes.name,
                   COALESCE(array_agg(tm.symbol ORDER BY tm.symbol) FILTER (WHERE tm.symbol IS NOT NULL), '{}') AS member_symbols
              FROM themes LEFT JOIN theme_members tm ON tm.theme_id = themes.id
             GROUP BY themes.id ORDER BY themes.id
            """
        ).fetchall()
    as_of = max((row["trade_date"] for row in rows if row["trade_date"]), default=None)
    stocks = {row["symbol"]: stock_record(row, as_of) for row in rows}
    return {
        "as_of": as_of,
        "source": "baostock",
        "stock_count": len(stocks),
        "coverage_count": sum(as_of is not None and row["trade_date"] == as_of for row in rows),
        "stocks": list(stocks.values()),
        "themes": [theme_record(theme, stocks, as_of) for theme in themes],
    }


@router.post("/import", response_model=ImportResult)
def import_vendor_flow(payload: FlowImport):
    try:
        rows = parse_net_csv(payload.csv)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    with connect() as db:
        universe = {row["symbol"] for row in db.execute(UNIVERSE_SQL)}
        outside = sorted({row[0] for row in rows} - universe)
        if outside:
            sample = "、".join(outside[:5])
            if len(outside) > 5:
                sample += f" 等 {len(outside)} 只"
            raise HTTPException(status_code=422, detail=f"请先将证券加入自选或题材：{sample}")

        with db.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO flow_net_daily (symbol, trade_date, net_amount, main_net_amount, source)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (symbol, trade_date, source) DO UPDATE
                SET net_amount = EXCLUDED.net_amount, main_net_amount = EXCLUDED.main_net_amount,
                    imported_at = clock_timestamp()
                WHERE (flow_net_daily.net_amount, flow_net_daily.main_net_amount)
                      IS DISTINCT FROM (EXCLUDED.net_amount, EXCLUDED.main_net_amount)
                """,
                ((*row, payload.source) for row in sorted(rows)),
            )
    return {"source": payload.source, "imported": len(rows), "latest_date": max(row[1] for row in rows)}
