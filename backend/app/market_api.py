from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel

from app.db import connect
from app.market_scan import (
    AMOUNT_RATIO_THRESHOLD,
    HOT_THEME_TOP_N,
    MIN_HOT_THEME_AMOUNT,
    MIN_HOT_THEME_VOLUME_RATIO,
    STALE_AFTER_HOURS,
)


SIGNAL_VALUES = Literal[
    "hot_theme_momentum", "volume_breakout", "volume_selloff", "volume_surge_unconfirmed",
    "normal", "insufficient_history", "unavailable", "st_excluded", "upper_limit_excluded",
]

MARKET_ROWS_SQL = """
    SELECT instrument.symbol, instrument.name, instrument.exchange, instrument.board, instrument.sector,
           COALESCE(scan_instrument.is_st, instrument.is_st) AS is_st,
           member.quote_status,
           COALESCE((quote.vendor_time AT TIME ZONE 'Asia/Shanghai')::date, bar.trade_date, latest.trade_date) AS trade_date,
           quote.vendor_time, COALESCE(quote.open_price, bar.open) AS open,
           COALESCE(quote.high_price, bar.high) AS high, COALESCE(quote.low_price, bar.low) AS low,
           COALESCE(quote.close, bar.close, latest.close) AS close,
           COALESCE(quote.preclose, bar.preclose, latest.preclose) AS preclose,
           COALESCE(quote.volume, bar.volume, latest.volume) AS volume,
           COALESCE(quote.amount, bar.amount, latest.amount) AS amount,
           COALESCE(quote.turnover_rate, bar.turnover_rate, latest.turnover_rate) AS turnover_rate,
           COALESCE(quote.volume_ratio, bar.volume_ratio, latest.volume_ratio) AS volume_ratio,
           COALESCE(quote.pct_change, bar.pct_change, latest.pct_change) AS pct_change,
           bar.estimated_net_flow,
           COALESCE(quote.estimated_main_flow, bar.estimated_main_flow) AS estimated_main_flow,
           COALESCE(quote.estimated_main_flow_pct, bar.estimated_flow_ratio) AS estimated_flow_ratio,
           CASE WHEN quote.estimated_main_flow IS NOT NULL
                THEN (quote.vendor_time AT TIME ZONE 'Asia/Shanghai')::date
                ELSE bar.flow_as_of END AS flow_as_of,
           COALESCE(quote.at_upper_limit, bar.at_upper_limit) AS at_upper_limit,
           history.average_amount_20, history.average_close_20, history.average_turnover_rate_20,
           history.baseline_days,
           hot.rank AS hot_theme_rank, hot.names AS hot_theme_names
      FROM market_scan_universe member
      JOIN market_instruments instrument USING (symbol)
      JOIN market_scan_snapshots snapshot ON snapshot.id = member.snapshot_id
      LEFT JOIN market_scan_instruments scan_instrument
        ON scan_instrument.snapshot_id = member.snapshot_id AND scan_instrument.symbol = member.symbol
      LEFT JOIN market_daily_bars bar
        ON bar.source = %s AND bar.symbol = member.symbol AND bar.trade_date = snapshot.trade_date
      LEFT JOIN market_scan_quotes quote
        ON quote.snapshot_id = member.snapshot_id AND quote.symbol = member.symbol
      LEFT JOIN LATERAL (
          SELECT trade_date, close, preclose, volume, amount, turnover_rate, volume_ratio, pct_change
            FROM market_daily_bars
           WHERE source = %s AND symbol = member.symbol AND trade_date <= snapshot.trade_date
           ORDER BY trade_date DESC LIMIT 1
      ) latest ON true
      LEFT JOIN LATERAL (
          SELECT AVG(prior.amount) AS average_amount_20,
                 AVG(prior.close) AS average_close_20,
                 AVG(prior.turnover_rate) AS average_turnover_rate_20,
                 COUNT(*) AS baseline_days
            FROM (
                SELECT amount, close, turnover_rate
                  FROM market_daily_bars
                 WHERE source = %s AND symbol = member.symbol AND trade_date < %s
                   AND volume > 0 AND amount > 0
                 ORDER BY trade_date DESC LIMIT 20
            ) prior
      ) history ON true
      LEFT JOIN LATERAL (
          SELECT MIN(theme.rank) AS rank, array_agg(theme.name ORDER BY theme.rank) AS names
            FROM market_scan_theme_members theme_member
            JOIN market_scan_themes theme
              ON theme.snapshot_id = theme_member.snapshot_id AND theme.theme_key = theme_member.theme_key
           WHERE theme_member.snapshot_id = member.snapshot_id
             AND theme_member.symbol = member.symbol AND theme.rank <= %s
      ) hot ON true
     WHERE member.snapshot_id = %s
"""


class MarketMetadata(BaseModel):
    as_of: str | None
    reported_trade_date: str | None
    source: str | None
    theme_source: str | None
    flow_source: str | None
    theme_flow_source: str | None
    status: Literal["ready", "partial", "stale", "unavailable"]
    universe_count: int
    coverage_count: int
    coverage_pct: float
    history_coverage_count: int
    signal_coverage_count: int
    captured_at: datetime | None
    stale_after: datetime | None
    up_count: int
    down_count: int
    flat_count: int
    suspended_count: int
    missing_count: int


class MarketStock(BaseModel):
    rank: int | None
    symbol: str
    name: str
    exchange: Literal["SH", "SZ", "BJ"]
    board: str
    sector: str
    is_st: bool | None
    st_status_source: Literal["provider", "name_prefix", "unknown"]
    trade_date: str | None
    quote_status: Literal["quoted", "suspended", "missing"]
    source: str
    close: float | None
    pct_change: float | None
    turnover_rate: float | None
    amount: float | None
    volume: int | None
    preclose: float | None
    average_amount_20: float | None
    amount_ratio: float | None
    average_close_20: float | None
    average_turnover_rate_20: float | None
    turnover_rate_ratio: float | None
    volume_ratio: float | None
    estimated_net_flow_cny: float | None
    estimated_main_flow_cny: float | None
    estimated_flow_ratio_pct: float | None
    flow_source: str | None
    flow_as_of: str | None
    at_upper_limit: bool | None
    hot_theme_rank: int | None
    hot_theme_names: list[str]
    candidate: bool
    signal: SIGNAL_VALUES
    signal_score: float | None
    score_basis: Literal["amount_ratio_x_return", "volume_ratio_x_return"] | None
    reasons: list[str]
    is_stale: bool
    history_coverage: bool
    signal_coverage: bool


class MarketTheme(BaseModel):
    provider_key: str
    rank: int
    theme_key: str
    name: str
    heat_score: float | None
    pct_change: float | None
    reported_amount_cny: float | None
    estimated_net_flow_cny: float | None
    estimated_main_flow_cny: float | None
    estimated_flow_ratio_pct: float | None
    flow_source: str | None
    flow_as_of: str | None
    advancing_count: int | None
    declining_count: int | None
    limit_up_count: int | None
    limit_down_count: int | None
    leader_symbol: str | None
    leader_name: str | None
    breadth_score: float | None
    amount: float | None
    up_amount: float | None
    down_amount: float | None
    flat_amount: float | None
    unclassified_amount: float | None
    up_member_count: int
    down_member_count: int
    flat_member_count: int
    unclassified_member_count: int
    member_count: int
    coverage_count: int
    members_url: str


class MarketOverview(MarketMetadata):
    market_change_pct: float | None
    themes: list[MarketTheme]


class MarketPage(MarketMetadata):
    total: int
    items: list[MarketStock]


class MarketThemePage(MarketMetadata):
    total: int
    items: list[MarketTheme]


class MarketMemberPage(MarketMetadata):
    theme_key: str
    theme_name: str
    total: int
    items: list[MarketStock]


def current_context(db):
    snapshot = db.execute(
        "SELECT * FROM market_scan_snapshots WHERE status = 'complete' ORDER BY captured_at DESC, id DESC LIMIT 1"
    ).fetchone()
    latest = db.execute("SELECT * FROM market_scan_snapshots ORDER BY captured_at DESC, id DESC LIMIT 1").fetchone()
    if snapshot is None:
        return None, latest, "partial" if latest else "unavailable"

    attempt = db.execute(
        "SELECT id, captured_at FROM market_scan_snapshots WHERE source = %s ORDER BY captured_at DESC, id DESC LIMIT 1",
        (snapshot["source"],),
    ).fetchone()
    if latest and latest["id"] != snapshot["id"] and (
        latest["captured_at"] > snapshot["captured_at"]
        or (latest["captured_at"] == snapshot["captured_at"] and latest["id"] > snapshot["id"])
    ):
        return None, latest, "partial"
    if attempt and attempt["id"] != snapshot["id"] and attempt["captured_at"] > snapshot["captured_at"]:
        status = "partial"
    elif datetime.now(timezone.utc) > snapshot["captured_at"] + timedelta(hours=STALE_AFTER_HOURS):
        status = "stale"
    else:
        status = "ready"
    return snapshot, latest, status


def coverage_percent(snapshot):
    if snapshot is None or not snapshot["universe_count"]:
        return 0.0
    return float(Decimal(snapshot["coverage_count"]) * 100 / snapshot["universe_count"])


def coverage_counts(db, snapshot):
    if snapshot is None:
        return 0, 0
    result = db.execute(
        """
        SELECT COUNT(*) FILTER (WHERE prior.baseline_days >= 20) AS history_count,
               COUNT(*) FILTER (
                   WHERE member.quote_status = 'quoted'
                     AND COALESCE((quote.vendor_time AT TIME ZONE 'Asia/Shanghai')::date, bar.trade_date) = %s
                     AND (
                       prior.baseline_days >= 20 OR (
                           hot.rank IS NOT NULL
                           AND COALESCE(quote.pct_change, bar.pct_change) IS NOT NULL
                           AND COALESCE(quote.amount, bar.amount) IS NOT NULL
                           AND COALESCE(quote.volume_ratio, bar.volume_ratio) IS NOT NULL
                           AND COALESCE(quote.estimated_main_flow, bar.estimated_main_flow) IS NOT NULL
                           AND CASE WHEN quote.estimated_main_flow IS NOT NULL
                                    THEN (quote.vendor_time AT TIME ZONE 'Asia/Shanghai')::date
                                    ELSE bar.flow_as_of END = %s
                       )
                   )
               ) AS signal_count
          FROM market_scan_universe member
          LEFT JOIN market_daily_bars bar
            ON bar.source = %s AND bar.symbol = member.symbol AND bar.trade_date = %s
          LEFT JOIN market_scan_quotes quote
            ON quote.snapshot_id = member.snapshot_id AND quote.symbol = member.symbol
          LEFT JOIN LATERAL (
              SELECT COUNT(*) AS baseline_days
                FROM (
                    SELECT trade_date FROM market_daily_bars
                     WHERE source = %s AND symbol = member.symbol AND trade_date < %s
                       AND amount > 0 AND volume > 0
                     ORDER BY trade_date DESC LIMIT 20
                ) recent
          ) prior ON true
          LEFT JOIN LATERAL (
              SELECT MIN(theme.rank) AS rank
                FROM market_scan_theme_members theme_member
                JOIN market_scan_themes theme
                  ON theme.snapshot_id = theme_member.snapshot_id AND theme.theme_key = theme_member.theme_key
               WHERE theme_member.snapshot_id = member.snapshot_id AND theme_member.symbol = member.symbol
                 AND theme.rank <= %s
          ) hot ON true
         WHERE member.snapshot_id = %s
        """,
        (snapshot["trade_date"], snapshot["trade_date"], snapshot["history_source"], snapshot["trade_date"],
         snapshot["history_source"], snapshot["trade_date"], HOT_THEME_TOP_N, snapshot["id"]),
    ).fetchone()
    return result["history_count"], result["signal_count"]


def metadata(db, snapshot, latest, status):
    source_row = snapshot or latest
    result = {
        "as_of": source_row["trade_date"].isoformat() if source_row else None,
        "reported_trade_date": (source_row["reported_trade_date"].isoformat()
                                if source_row and source_row["reported_trade_date"] else None),
        "source": source_row["source"] if source_row else None,
        "theme_source": (source_row["theme_source"] or None) if source_row else None,
        "flow_source": (source_row["flow_source"] or None) if source_row else None,
        "theme_flow_source": (source_row["theme_flow_source"] or None) if source_row else None,
        "status": status,
        "universe_count": source_row["universe_count"] if source_row else 0,
        "coverage_count": source_row["coverage_count"] if source_row else 0,
        "coverage_pct": coverage_percent(source_row),
        "history_coverage_count": 0,
        "signal_coverage_count": 0,
        "captured_at": source_row["captured_at"] if source_row else None,
        "stale_after": source_row["captured_at"] + timedelta(hours=STALE_AFTER_HOURS) if source_row else None,
        "up_count": source_row["up_count"] if source_row else 0,
        "down_count": source_row["down_count"] if source_row else 0,
        "flat_count": source_row["flat_count"] if source_row else 0,
        "suspended_count": source_row["suspended_count"] if source_row else 0,
        "missing_count": source_row["missing_count"] if source_row else 0,
    }
    if snapshot:
        result["history_coverage_count"], result["signal_coverage_count"] = coverage_counts(db, snapshot)
    return result


def st_status(row):
    if row["is_st"] is not None:
        return row["is_st"], "provider"
    name = row["name"].strip().upper().replace("＊", "*")
    if name.startswith("ST") or name.startswith("*ST"):
        return True, "name_prefix"
    return None, "unknown"


def current_flow(row, snapshot):
    fields = (row["estimated_net_flow"], row["estimated_main_flow"], row["estimated_flow_ratio"])
    source = snapshot["flow_source"] or None
    if row["flow_as_of"] != snapshot["trade_date"] or all(value is None for value in fields) or source is None:
        return None, None, None, None
    return *fields, source


def historical_signal(row):
    average_amount = row["average_amount_20"]
    average_close = row["average_close_20"]
    average_turnover = row["average_turnover_rate_20"]
    amount_ratio = row["amount"] / average_amount if average_amount and average_amount > 0 else None
    turnover_ratio = row["turnover_rate"] / average_turnover if row["turnover_rate"] is not None and average_turnover and average_turnover > 0 else None
    if amount_ratio is None or amount_ratio < AMOUNT_RATIO_THRESHOLD:
        return "normal", False, None, None, amount_ratio, turnover_ratio, ["成交额未达到前 20 个有成交交易日均值的 1.5 倍"]
    if row["pct_change"] is not None and row["pct_change"] > 0 and row["close"] > average_close:
        return "volume_breakout", True, amount_ratio * row["pct_change"], "amount_ratio_x_return", amount_ratio, turnover_ratio, [
            f"成交额为前 20 日均值的 {amount_ratio:.2f} 倍", f"当日涨幅 {row['pct_change']}% 且收盘高于 20 日均价",
        ]
    if row["pct_change"] is not None and row["pct_change"] < 0:
        return "volume_selloff", False, None, None, amount_ratio, turnover_ratio, ["成交额显著放大但当日收跌"]
    return "volume_surge_unconfirmed", False, None, None, amount_ratio, turnover_ratio, ["成交额显著放大，价格趋势尚未同时确认"]


def calculate_stock_signal(row, snapshot):
    is_st, st_source = st_status(row)
    baseline_ready = row["baseline_days"] >= 20
    reasons = []
    candidate = False
    score = None
    score_basis = None
    amount_ratio = None
    turnover_ratio = None
    estimated_main_flow = row["estimated_main_flow"]
    current_quote_ready = row["quote_status"] == "quoted" and row["trade_date"] == snapshot["trade_date"]

    if not current_quote_ready:
        signal = "unavailable"
        if row["quote_status"] == "suspended":
            reasons.append("证券当日停牌，没有当日可交易报价")
        elif row["quote_status"] == "missing":
            reasons.append("当前行情快照未覆盖该证券")
        else:
            reasons.append("缺少与扫描交易日匹配的报价")
    elif baseline_ready:
        signal, candidate, score, score_basis, amount_ratio, turnover_ratio, reasons = historical_signal(row)
    else:
        signal = "insufficient_history"
        reasons.append(f"有效历史不足 20 个交易日（当前 {row['baseline_days']} 日）")

    current_flow_ready = (
        row["flow_as_of"] == snapshot["trade_date"] and estimated_main_flow is not None
        and bool(snapshot["flow_source"])
    )
    theme_ready = row["hot_theme_rank"] is not None
    hot_momentum = (
        current_quote_ready and theme_ready and current_flow_ready
        and row["pct_change"] is not None and row["pct_change"] > 0
        and row["amount"] is not None and row["amount"] >= MIN_HOT_THEME_AMOUNT
        and row["volume_ratio"] is not None and row["volume_ratio"] >= MIN_HOT_THEME_VOLUME_RATIO
        and estimated_main_flow > 0
    )
    if hot_momentum:
        signal = "hot_theme_momentum"
        candidate = True
        score = row["volume_ratio"] * row["pct_change"]
        score_basis = "volume_ratio_x_return"
        reasons = [
            f"属于排名前 {HOT_THEME_TOP_N} 的热门题材，最佳排名第 {row['hot_theme_rank']} 位：{'、'.join(row['hot_theme_names'] or [])}",
            f"当日涨幅 {row['pct_change']}%，成交额 ¥{row['amount']:,.0f}，量比 {row['volume_ratio']}",
            f"数据源估算主力资金净流入 ¥{estimated_main_flow:,.0f}，来源 {snapshot['flow_source'] or '未标明'}",
        ]

    if is_st:
        candidate = False
        signal = "st_excluded"
        reasons.append("ST 证券不纳入短线模拟候选")
    if row["at_upper_limit"] is True:
        candidate = False
        signal = "upper_limit_excluded"
        reasons.append("数据源确认收盘涨停，排除买入候选")
    elif candidate and row["at_upper_limit"] is None:
        reasons.append("数据源未提供涨停状态，因此未执行涨停排除")
    if candidate and st_source == "unknown":
        reasons.append("数据源未提供 ST 标记，仅按名称前缀进行检查")
    if current_quote_ready and not baseline_ready and not hot_momentum:
        reasons.append("当前候选筛选不把量比或资金流当作 20 日均值替代")

    return {
        "is_st": is_st, "st_status_source": st_source, "amount_ratio": amount_ratio,
        "turnover_ratio": turnover_ratio, "candidate": candidate, "signal": signal,
        "signal_score": score, "score_basis": score_basis, "reasons": reasons,
    }


def quote_stock_rows(db, snapshot, *, symbols=None):
    if snapshot is None:
        return []
    params = [snapshot["history_source"], snapshot["history_source"], snapshot["history_source"],
              snapshot["trade_date"], HOT_THEME_TOP_N, snapshot["id"]]
    sql = MARKET_ROWS_SQL
    if symbols is not None:
        sql += " AND member.symbol = ANY(%s)"
        params.append(symbols)
    sql += " ORDER BY member.symbol"

    items = []
    for row in db.execute(sql, params).fetchall():
        signal = calculate_stock_signal(row, snapshot)
        flow_fields = current_flow(row, snapshot)
        flow_as_of = row["flow_as_of"] if flow_fields[3] else None
        history_coverage = row["baseline_days"] >= 20
        signal_coverage = row["quote_status"] == "quoted" and row["trade_date"] == snapshot["trade_date"] and (
            history_coverage or (
                row["hot_theme_rank"] is not None and row["pct_change"] is not None
                and row["amount"] is not None and row["volume_ratio"] is not None
                and flow_as_of == snapshot["trade_date"] and row["estimated_main_flow"] is not None
            )
        )
        items.append({
            "rank": None, "symbol": row["symbol"], "name": row["name"], "exchange": row["exchange"],
            "board": row["board"], "sector": row["sector"], "is_st": signal["is_st"],
            "st_status_source": signal["st_status_source"],
            "trade_date": row["trade_date"].isoformat() if row["trade_date"] else None,
            "quote_status": row["quote_status"], "source": snapshot["source"],
            "close": row["close"], "pct_change": row["pct_change"], "turnover_rate": row["turnover_rate"],
            "amount": row["amount"], "volume": row["volume"], "preclose": row["preclose"],
            "average_amount_20": row["average_amount_20"] if history_coverage else None,
            "amount_ratio": signal["amount_ratio"],
            "average_close_20": row["average_close_20"] if history_coverage else None,
            "average_turnover_rate_20": row["average_turnover_rate_20"] if history_coverage else None,
            "turnover_rate_ratio": signal["turnover_ratio"], "volume_ratio": row["volume_ratio"],
            "estimated_net_flow_cny": flow_fields[0], "estimated_main_flow_cny": flow_fields[1],
            "estimated_flow_ratio_pct": flow_fields[2], "flow_source": flow_fields[3],
            "flow_as_of": flow_as_of.isoformat() if flow_as_of else None,
            "at_upper_limit": row["at_upper_limit"], "hot_theme_rank": row["hot_theme_rank"],
            "hot_theme_names": row["hot_theme_names"] or [], "candidate": signal["candidate"],
            "signal": signal["signal"], "signal_score": signal["signal_score"],
            "score_basis": signal["score_basis"], "reasons": signal["reasons"],
            "is_stale": row["trade_date"] is not None and row["trade_date"] != snapshot["trade_date"],
            "history_coverage": history_coverage, "signal_coverage": signal_coverage,
        })
    items.sort(key=lambda item: (
        not item["candidate"], -Decimal(str(item["signal_score"] or 0)),
        item["hot_theme_rank"] or 10_001, -Decimal(str(item["amount_ratio"] or 0)), item["symbol"],
    ))
    for rank, item in enumerate(items, 1):
        item["rank"] = rank
    return items


def theme_rows(db, snapshot, *, offset=0, limit=50):
    if snapshot is None:
        return [], 0
    total = db.execute(
        "SELECT COUNT(*) AS count FROM market_scan_themes WHERE snapshot_id = %s", (snapshot["id"],)
    ).fetchone()["count"]
    rows = db.execute(
        """
        SELECT theme_key, name, rank, heat_score, pct_change, reported_amount,
               estimated_net_flow, estimated_main_flow, estimated_flow_ratio,
               advancing_count, declining_count, limit_up_count, limit_down_count,
               leader_symbol, leader_name
          FROM market_scan_themes WHERE snapshot_id = %s ORDER BY rank LIMIT %s OFFSET %s
        """,
        (snapshot["id"], limit, offset),
    ).fetchall()
    items = []
    for theme in rows:
        members = db.execute(
            """
            SELECT COALESCE(quote.pct_change, bar.pct_change) AS pct_change,
                   COALESCE(quote.amount, bar.amount) AS amount
              FROM market_scan_theme_members member
              JOIN market_scan_universe universe
                ON universe.snapshot_id = member.snapshot_id AND universe.symbol = member.symbol
             LEFT JOIN market_scan_quotes quote
                ON quote.snapshot_id = member.snapshot_id AND quote.symbol = member.symbol
              LEFT JOIN market_daily_bars bar
                ON bar.source = %s AND bar.symbol = member.symbol AND bar.trade_date = %s
               AND universe.quote_status = 'quoted'
             WHERE member.snapshot_id = %s AND member.theme_key = %s
               AND universe.quote_status = 'quoted'
            """,
            (snapshot["history_source"], snapshot["trade_date"], snapshot["id"], theme["theme_key"]),
        ).fetchall()
        totals = {key: Decimal(0) for key in ("up_amount", "down_amount", "flat_amount", "unclassified_amount")}
        breadth = {key: 0 for key in ("up_member_count", "down_member_count", "flat_member_count", "unclassified_member_count")}
        covered = 0
        for member in members:
            if member["amount"] is None:
                continue
            covered += 1
            change = member["pct_change"]
            if change is None:
                amount_key, count_key = "unclassified_amount", "unclassified_member_count"
            elif change > 0:
                amount_key, count_key = "up_amount", "up_member_count"
            elif change < 0:
                amount_key, count_key = "down_amount", "down_member_count"
            else:
                amount_key, count_key = "flat_amount", "flat_member_count"
            totals[amount_key] += member["amount"]
            breadth[count_key] += 1
        has_flow = snapshot["theme_flow_source"] and any((
            theme["estimated_net_flow"] is not None,
            theme["estimated_main_flow"] is not None,
            theme["estimated_flow_ratio"] is not None,
        ))
        amount = sum(totals.values()) if covered else None
        breadth_score = (
            (breadth["up_member_count"] - breadth["down_member_count"]) * 100 / covered
            if covered else None
        )
        items.append({
            "provider_key": theme["theme_key"], "rank": theme["rank"],
            "theme_key": theme["theme_key"], "name": theme["name"],
            "heat_score": theme["heat_score"], "pct_change": theme["pct_change"],
            "reported_amount_cny": theme["reported_amount"],
            "estimated_net_flow_cny": theme["estimated_net_flow"] if has_flow else None,
            "estimated_main_flow_cny": theme["estimated_main_flow"] if has_flow else None,
            "estimated_flow_ratio_pct": theme["estimated_flow_ratio"] if has_flow else None,
            "flow_source": snapshot["theme_flow_source"] if has_flow else None,
            "flow_as_of": snapshot["trade_date"].isoformat() if has_flow else None,
            "advancing_count": theme["advancing_count"],
            "declining_count": theme["declining_count"],
            "limit_up_count": theme["limit_up_count"],
            "limit_down_count": theme["limit_down_count"],
            "leader_symbol": theme["leader_symbol"],
            "leader_name": theme["leader_name"],
            "breadth_score": breadth_score,
            "amount": amount, **(totals if covered else dict.fromkeys(totals)), **breadth,
            "member_count": len(members), "coverage_count": covered,
            "members_url": f"/api/market/themes/{quote(theme['theme_key'], safe='')}/members",
        })
    return items, total


def router_metadata(db, snapshot, latest, status):
    result = metadata(db, snapshot, latest, status)
    return result


router = APIRouter(prefix="/market", tags=["market scanner"])


@router.get("/overview", response_model=MarketOverview)
def overview():
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        snapshot, latest, status = current_context(db)
        meta = router_metadata(db, snapshot, latest, status)
        themes, _ = theme_rows(db, snapshot, offset=0, limit=12)
    return {**meta, "market_change_pct": snapshot["market_change_pct"] if snapshot else None, "themes": themes}


@router.get("/scanner", response_model=MarketPage)
def scanner(
    signal: Annotated[SIGNAL_VALUES | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0, le=12_000)] = 0,
):
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        snapshot, latest, status = current_context(db)
        items = quote_stock_rows(db, snapshot)
        if signal is not None:
            items = [item for item in items if item["signal"] == signal]
        meta = router_metadata(db, snapshot, latest, status)
    return {**meta, "total": len(items), "items": items[offset:offset + limit]}


@router.get("/themes", response_model=MarketThemePage)
def themes(limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0, le=10_000)] = 0):
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        snapshot, latest, status = current_context(db)
        meta = router_metadata(db, snapshot, latest, status)
        items, total = theme_rows(db, snapshot, offset=offset, limit=limit)
    return {**meta, "total": total, "items": items}


@router.get("/themes/{theme_key}/members", response_model=MarketMemberPage)
def theme_members(
    theme_key: Annotated[str, Path(min_length=1, max_length=120)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0, le=12_000)] = 0,
):
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        snapshot, latest, status = current_context(db)
        theme = db.execute(
            "SELECT name FROM market_scan_themes WHERE snapshot_id = %s AND theme_key = %s",
            (snapshot["id"], theme_key),
        ).fetchone() if snapshot else None
        if theme is None:
            raise HTTPException(status_code=404, detail="当前完整扫描快照中没有该题材")
        count = db.execute(
            "SELECT COUNT(*) AS count FROM market_scan_theme_members WHERE snapshot_id = %s AND theme_key = %s",
            (snapshot["id"], theme_key),
        ).fetchone()["count"]
        member_rows = db.execute(
            """
            SELECT symbol, member_rank FROM market_scan_theme_members
             WHERE snapshot_id = %s AND theme_key = %s ORDER BY member_rank NULLS LAST, symbol
             LIMIT %s OFFSET %s
            """,
            (snapshot["id"], theme_key, limit, offset),
        ).fetchall()
        items = quote_stock_rows(db, snapshot, symbols=[row["symbol"] for row in member_rows])
        ranks = {row["symbol"]: row["member_rank"] or index + offset + 1 for index, row in enumerate(member_rows)}
        for item in items:
            item["rank"] = ranks[item["symbol"]]
        meta = router_metadata(db, snapshot, latest, status)
    return {**meta, "theme_key": theme_key, "theme_name": theme["name"], "total": count, "items": items}
