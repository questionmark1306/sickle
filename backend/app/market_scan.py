from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas import Symbol


MAX_UNIVERSE = 12_000
MAX_HISTORY_ROWS = 300_000
MAX_TOPICS = 1_000
MAX_TOPIC_MEMBERS = 100_000
BASELINE_SESSIONS = 20
AMOUNT_RATIO_THRESHOLD = Decimal("1.5")
HOT_THEME_TOP_N = 20
MIN_HOT_THEME_AMOUNT = Decimal("100000000")
MIN_HOT_THEME_VOLUME_RATIO = Decimal("1.5")
STALE_AFTER_HOURS = 72


class Instrument(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    exchange: Literal["SH", "SZ", "BJ"]
    symbol: Symbol
    name: str = Field(min_length=1, max_length=80)
    board: str = Field(default="", max_length=80)
    sector: str = Field(default="", max_length=120)
    is_st: bool | None = None
    is_active: bool = True

    @field_validator("symbol")
    @classmethod
    def exchange_suffix_matches(cls, value, info):
        exchange = info.data.get("exchange")
        if exchange and value.split(".")[1] != exchange:
            raise ValueError("证券代码后缀须与交易所一致")
        return value


class DailyBar(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: Symbol
    trade_date: date
    open: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    high: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    low: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    close: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    preclose: Decimal | None = Field(default=None, gt=0, max_digits=16, decimal_places=4)
    volume: int = Field(ge=0, le=9_007_199_254_740_991)
    amount: Decimal = Field(ge=0, max_digits=20, decimal_places=2)
    turnover_rate: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=6)
    volume_ratio: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=6)
    pct_change: Decimal | None = Field(default=None, max_digits=12, decimal_places=6)
    estimated_net_flow: Decimal | None = Field(default=None, max_digits=20, decimal_places=2)
    estimated_main_flow: Decimal | None = Field(default=None, max_digits=20, decimal_places=2)
    estimated_flow_ratio: Decimal | None = Field(default=None, max_digits=12, decimal_places=6)
    flow_as_of: date | None = None
    at_upper_limit: bool | None = None

    @model_validator(mode="after")
    def valid_ohlc(self):
        if self.high < max(self.open, self.close) or self.low > min(self.open, self.close):
            raise ValueError("最高价和最低价须涵盖开盘价和收盘价")
        return self


class QuoteStatus(BaseModel):
    symbol: Symbol
    status: Literal["quoted", "suspended", "missing"]


class MarketQuote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: Symbol
    close: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    pct_change: Decimal | None = Field(default=None, max_digits=12, decimal_places=6)
    amount: Decimal = Field(ge=0, max_digits=20, decimal_places=2)
    volume: int = Field(ge=0, le=9_007_199_254_740_991)
    turnover_rate: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=6)
    volume_ratio: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=6)
    estimated_main_flow: Decimal | None = Field(default=None, max_digits=20, decimal_places=2)
    estimated_main_flow_pct: Decimal | None = Field(default=None, max_digits=12, decimal_places=6)
    vendor_time: datetime
    open: Decimal | None = Field(default=None, gt=0, max_digits=16, decimal_places=4)
    high: Decimal | None = Field(default=None, gt=0, max_digits=16, decimal_places=4)
    low: Decimal | None = Field(default=None, gt=0, max_digits=16, decimal_places=4)
    preclose: Decimal | None = Field(default=None, gt=0, max_digits=16, decimal_places=4)
    at_upper_limit: bool | None = None

    @field_validator("vendor_time")
    @classmethod
    def vendor_time_is_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("报价时间须包含时区")
        return value

    @model_validator(mode="after")
    def valid_quote_ohlc(self):
        if self.high is not None and self.high < max(self.close, self.open or self.close):
            raise ValueError("报价最高价须涵盖开盘价和现价")
        if self.low is not None and self.low > min(self.close, self.open or self.close):
            raise ValueError("报价最低价须涵盖开盘价和现价")
        if self.high is not None and self.low is not None and self.high < self.low:
            raise ValueError("报价最高价不得低于最低价")
        return self


class Topic(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    key: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=120)
    rank: int = Field(ge=1, le=MAX_TOPICS)
    heat_score: Decimal | None = Field(default=None, max_digits=16, decimal_places=6)
    pct_change: Decimal | None = Field(default=None, max_digits=12, decimal_places=6)
    reported_amount: Decimal | None = Field(default=None, ge=0, max_digits=20, decimal_places=2)
    estimated_net_flow: Decimal | None = Field(default=None, max_digits=20, decimal_places=2)
    estimated_main_flow: Decimal | None = Field(default=None, max_digits=20, decimal_places=2)
    estimated_flow_ratio: Decimal | None = Field(default=None, max_digits=12, decimal_places=6)
    advancing_count: int | None = Field(default=None, ge=0)
    declining_count: int | None = Field(default=None, ge=0)
    limit_up_count: int | None = Field(default=None, ge=0)
    limit_down_count: int | None = Field(default=None, ge=0)
    leader_symbol: Symbol | None = None
    leader_name: str | None = Field(default=None, max_length=120)
    members: list[Symbol] = Field(default_factory=list, max_length=MAX_UNIVERSE)

    @field_validator("members")
    @classmethod
    def unique_members(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("题材成分证券代码重复")
        return value


class MarketSnapshot(BaseModel):
    """Provider-neutral, validated input contract. Construct only from a complete source adapter response."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    trade_date: date
    captured_at: datetime
    reported_trade_date: date
    source: str = Field(min_length=1, max_length=80)
    history_source: str = Field(default="", max_length=80)
    theme_source: str = Field(default="", max_length=80)
    theme_flow_source: str = Field(default="", max_length=80)
    flow_source: str = Field(default="", max_length=80)
    universe_complete: bool
    market_change_pct: Decimal | None = Field(default=None, max_digits=12, decimal_places=6)
    universe: list[Instrument] = Field(max_length=MAX_UNIVERSE)
    quote_statuses: list[QuoteStatus] = Field(max_length=MAX_UNIVERSE)
    quotes: list[MarketQuote] = Field(default_factory=list, max_length=MAX_UNIVERSE)
    history: list[DailyBar] = Field(max_length=MAX_HISTORY_ROWS)
    themes: list[Topic] = Field(default_factory=list, max_length=MAX_TOPICS)

    @field_validator("captured_at")
    @classmethod
    def captured_time_is_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("采集时间须包含时区")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_snapshot(self):
        symbols = [instrument.symbol for instrument in self.universe]
        if len(set(symbols)) != len(symbols):
            raise ValueError("股票清单中证券代码重复")
        statuses = {item.symbol: item.status for item in self.quote_statuses}
        if len(statuses) != len(self.quote_statuses) or set(statuses) != set(symbols):
            raise ValueError("每只证券须有且仅有一个行情状态")
        bars = {(item.symbol, item.trade_date): item for item in self.history}
        if len(bars) != len(self.history):
            raise ValueError("行情中证券代码和交易日期重复")
        universe_set = set(symbols)
        if any(item.trade_date > self.trade_date for item in self.history):
            raise ValueError("历史行情不得晚于扫描交易日期")
        if self.reported_trade_date is not None and self.reported_trade_date != self.trade_date:
            raise ValueError("数据源报告日期与交易日历日期不一致")
        if any(item.flow_as_of is not None and item.flow_as_of > self.trade_date for item in self.history):
            raise ValueError("资金数据日期不得晚于扫描交易日期")
        if self.history and not self.history_source:
            raise ValueError("历史日线须有独立数据源标记")
        if any(quote.estimated_main_flow is not None for quote in self.quotes) and not self.flow_source:
            raise ValueError("个股估算主力净流入须有独立数据源标记")
        if any(symbol not in universe_set for symbol, _ in bars):
            raise ValueError("历史行情证券须属于当前全市场清单")
        latest = {(item.symbol, item.trade_date) for item in self.history if item.trade_date == self.trade_date}
        quoted = {symbol for symbol, status in statuses.items() if status == "quoted"}
        quotes = {item.symbol for item in self.quotes}
        if len(quotes) != len(self.quotes) or quotes - universe_set:
            raise ValueError("全市场现价重复或不属于当前股票清单")
        if self.quotes and quotes != quoted:
            raise ValueError("全市场现价与证券状态清单不一致")
        if self.universe_complete and (not self.quotes or quotes != quoted):
            raise ValueError("完整快照必须为所有正常交易证券提供现价")
        if any(quote.vendor_time.astimezone(timezone(timedelta(hours=8))).date() != self.trade_date
               for quote in self.quotes):
            raise ValueError("每只股票供应商报价时间须与交易日历日期一致")
        if {symbol for symbol, _ in latest} - quoted:
            raise ValueError("历史日线当日记录与证券报价状态不一致")
        if self.universe_complete and any(status == "missing" for status in statuses.values()):
            raise ValueError("完整扫描中不得含未确认行情状态的证券")
        topic_keys = [topic.key for topic in self.themes]
        topic_ranks = [topic.rank for topic in self.themes]
        if len(set(topic_keys)) != len(topic_keys) or len(set(topic_ranks)) != len(topic_ranks):
            raise ValueError("题材代码或排名重复")
        if any(member not in universe_set for topic in self.themes for member in topic.members):
            raise ValueError("题材成分股必须属于当前全市场清单")
        if any(topic.leader_symbol and topic.leader_symbol not in universe_set for topic in self.themes):
            raise ValueError("题材领涨证券必须属于当前全市场清单")
        if self.themes and not self.theme_source:
            raise ValueError("题材数据存在时须标明来源")
        if any(item.estimated_net_flow is not None and not self.flow_source for item in self.history):
            raise ValueError("个股估算净流入数据须标明来源")
        if any(item.estimated_main_flow is not None and not self.flow_source for item in self.history):
            raise ValueError("个股估算主力净流入数据须标明来源")
        if any(item.estimated_flow_ratio is not None and not self.flow_source for item in self.history):
            raise ValueError("个股估算净流入比例须标明来源")
        if any(
            (item.estimated_net_flow is not None or item.estimated_main_flow is not None or item.estimated_flow_ratio is not None)
            and not item.flow_as_of
            for item in self.history
        ):
            raise ValueError("个股估算资金数据须标明数据日期")
        if any(
            topic.estimated_net_flow is not None or topic.estimated_main_flow is not None or topic.estimated_flow_ratio is not None
            for topic in self.themes
        ) and not self.theme_flow_source:
            raise ValueError("题材估算资金数据须标明独立来源")
        return self


@dataclass(frozen=True)
class Signal:
    value: str
    candidate: bool
    score: Decimal | None
    reasons: tuple[str, ...]
    average_amount_20: Decimal | None
    average_close_20: Decimal | None
    amount_ratio: Decimal | None
    turnover_rate_ratio: Decimal | None


def calculate_signal(bar, previous):
    valid = [row for row in previous if row["volume"] > 0 and row["amount"] > 0]
    if len(valid) < BASELINE_SESSIONS:
        return Signal("insufficient_history", False, None, (f"有效历史不足 20 个交易日（当前 {len(valid)} 日）",), None, None, None, None)

    recent = valid[-BASELINE_SESSIONS:]
    average_amount = sum(row["amount"] for row in recent) / BASELINE_SESSIONS
    average_close = sum(row["close"] for row in recent) / BASELINE_SESSIONS
    avg_turnover = [row["turnover_rate"] for row in recent if row["turnover_rate"] is not None]
    amount_ratio = bar.amount / average_amount if average_amount else None
    turnover_ratio = bar.turnover_rate / (sum(avg_turnover) / len(avg_turnover)) if bar.turnover_rate is not None and avg_turnover and sum(avg_turnover) > 0 else None

    reasons = []
    if amount_ratio is None or amount_ratio < AMOUNT_RATIO_THRESHOLD:
        signal, candidate = "normal", False
        reasons.append("成交额未达到前 20 个有成交交易日均值的 1.5 倍")
    elif bar.pct_change is not None and bar.pct_change > 0 and bar.close > average_close:
        signal, candidate = "volume_breakout", True
        reasons.extend((
            f"成交额为前 20 日均值的 {amount_ratio.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)} 倍",
            f"当日涨幅 {bar.pct_change}% 且收盘高于 20 日均价",
        ))
    elif bar.pct_change is not None and bar.pct_change < 0:
        signal, candidate = "volume_selloff", False
        reasons.append("成交额显著放大但当日收跌")
    else:
        signal, candidate = "volume_surge_unconfirmed", False
        reasons.append("成交额显著放大，价格趋势尚未同时确认")

    score = amount_ratio * max(bar.pct_change or Decimal(0), Decimal(0)) if candidate and amount_ratio is not None else None
    return Signal(signal, candidate, score, tuple(reasons), average_amount, average_close, amount_ratio, turnover_ratio)


def snapshot_counts(snapshot):
    statuses = [item.status for item in snapshot.quote_statuses]
    latest = {item.symbol: item for item in snapshot.history if item.trade_date == snapshot.trade_date}
    up = sum(1 for bar in latest.values() if bar.pct_change is not None and bar.pct_change > 0)
    down = sum(1 for bar in latest.values() if bar.pct_change is not None and bar.pct_change < 0)
    flat = sum(1 for bar in latest.values() if bar.pct_change == 0)
    missing = statuses.count("missing")
    suspended = statuses.count("suspended")
    coverage = statuses.count("quoted")
    status = "complete" if snapshot.universe_complete and missing == 0 else "partial"
    if snapshot.quotes:
        up = sum(1 for quote in snapshot.quotes if quote.pct_change is not None and quote.pct_change > 0)
        down = sum(1 for quote in snapshot.quotes if quote.pct_change is not None and quote.pct_change < 0)
        flat = sum(1 for quote in snapshot.quotes if quote.pct_change == 0)
    return status, len(statuses), coverage, suspended, missing, up, down, flat


def persist_snapshot(db, snapshot: MarketSnapshot, *, verified_open_dates: set[date]):
    """Persist one normalized scan snapshot. Caller owns the transaction."""
    if snapshot.trade_date not in verified_open_dates:
        raise ValueError("扫描日期未经交易所日历确认")
    values = snapshot_counts(snapshot)
    status, universe_count, coverage, suspended, missing, up, down, flat = values
    existing = db.execute("SELECT id FROM market_scan_snapshots WHERE id = %s", (snapshot.id,)).fetchone()
    if existing:
        return {"id": snapshot.id, "status": status, "duplicate": True}

    db.execute(
        """
        INSERT INTO market_scan_snapshots
          (id, trade_date, reported_trade_date, captured_at, source, history_source, theme_source, theme_flow_source, flow_source, status, universe_complete,
           universe_count, coverage_count, suspended_count, missing_count, up_count, down_count,
           flat_count, market_change_pct)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (snapshot.id, snapshot.trade_date, snapshot.reported_trade_date, snapshot.captured_at, snapshot.source, snapshot.history_source, snapshot.theme_source,
         snapshot.theme_flow_source, snapshot.flow_source,
         status, snapshot.universe_complete, universe_count, coverage, suspended, missing, up, down, flat,
         snapshot.market_change_pct),
    )

    with db.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO market_instruments (symbol, name, exchange, board, sector, is_st, is_active, source)
            VALUES (%(symbol)s, %(name)s, %(exchange)s, %(board)s, %(sector)s, %(is_st)s, %(is_active)s, %(source)s)
            ON CONFLICT (symbol) DO NOTHING
            """,
            ({**instrument.model_dump(), "source": snapshot.source} for instrument in snapshot.universe),
        )
        cursor.executemany(
            """
            INSERT INTO market_scan_instruments (snapshot_id, symbol, name, is_st, is_active, sector, board)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            ((snapshot.id, item.symbol, item.name, item.is_st, item.is_active, item.sector, item.board)
             for item in snapshot.universe),
        )
        cursor.executemany(
            "INSERT INTO market_scan_universe (snapshot_id, symbol, quote_status) VALUES (%s, %s, %s)",
            ((snapshot.id, item.symbol, item.status) for item in snapshot.quote_statuses),
        )
        cursor.executemany(
            """
            INSERT INTO market_scan_quotes
              (snapshot_id, symbol, quote_source, vendor_time, close, pct_change, amount, volume,
               turnover_rate, volume_ratio, estimated_main_flow, estimated_main_flow_pct,
               open_price, high_price, low_price, preclose, at_upper_limit)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            ((snapshot.id, quote.symbol, snapshot.source, quote.vendor_time, quote.close, quote.pct_change,
              quote.amount, quote.volume, quote.turnover_rate, quote.volume_ratio,
              quote.estimated_main_flow, quote.estimated_main_flow_pct, quote.open, quote.high,
              quote.low, quote.preclose, quote.at_upper_limit) for quote in snapshot.quotes),
        )
        cursor.executemany(
            """
            INSERT INTO market_daily_bars
              (source, symbol, trade_date, open, high, low, close, preclose, volume, amount,
               turnover_rate, volume_ratio, pct_change, estimated_net_flow, estimated_main_flow,
               estimated_flow_ratio, flow_as_of, at_upper_limit)
            VALUES (%(source)s, %(symbol)s, %(trade_date)s, %(open)s, %(high)s, %(low)s, %(close)s,
                    %(preclose)s, %(volume)s, %(amount)s, %(turnover_rate)s, %(volume_ratio)s,
                    %(pct_change)s, %(estimated_net_flow)s, %(estimated_main_flow)s,
                    %(estimated_flow_ratio)s, %(flow_as_of)s, %(at_upper_limit)s)
            ON CONFLICT (source, symbol, trade_date) DO UPDATE SET
                open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low, close = EXCLUDED.close,
                preclose = EXCLUDED.preclose, volume = EXCLUDED.volume, amount = EXCLUDED.amount,
                turnover_rate = EXCLUDED.turnover_rate, volume_ratio = EXCLUDED.volume_ratio,
                pct_change = EXCLUDED.pct_change, estimated_net_flow = EXCLUDED.estimated_net_flow,
                estimated_main_flow = EXCLUDED.estimated_main_flow, estimated_flow_ratio = EXCLUDED.estimated_flow_ratio,
                flow_as_of = EXCLUDED.flow_as_of, at_upper_limit = EXCLUDED.at_upper_limit
            """,
            ({**bar.model_dump(), "source": snapshot.history_source} for bar in snapshot.history),
        )

    for topic in snapshot.themes:
        db.execute(
            """
            INSERT INTO market_scan_themes
              (snapshot_id, theme_key, name, rank, heat_score, pct_change, reported_amount,
               estimated_net_flow, estimated_main_flow, estimated_flow_ratio,
               advancing_count, declining_count, limit_up_count, limit_down_count, leader_symbol, leader_name)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (snapshot.id, topic.key, topic.name, topic.rank, topic.heat_score, topic.pct_change, topic.reported_amount,
             topic.estimated_net_flow, topic.estimated_main_flow, topic.estimated_flow_ratio,
             topic.advancing_count, topic.declining_count, topic.limit_up_count, topic.limit_down_count,
             topic.leader_symbol, topic.leader_name),
        )
        if topic.members:
            with db.cursor() as cursor:
                cursor.executemany(
                    """
                    INSERT INTO market_scan_theme_members (snapshot_id, theme_key, symbol, member_rank)
                    VALUES (%s, %s, %s, %s)
                    """,
                    ((snapshot.id, topic.key, symbol, rank) for rank, symbol in enumerate(topic.members, 1)),
                )
    return {"id": snapshot.id, "status": status, "duplicate": False}
