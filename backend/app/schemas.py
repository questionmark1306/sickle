import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator


def normalize_symbol(value):
    if not isinstance(value, str):
        raise ValueError("证券代码需要是文本")
    symbol = value.strip().upper()
    if not re.fullmatch(r"[0-9]{6}\.(SH|SZ|BJ)", symbol):
        raise ValueError("证券代码格式为 600519.SH、000858.SZ 或 920001.BJ")
    return symbol


def market_today():
    return datetime.now(timezone(timedelta(hours=8))).date()


Symbol = Annotated[str, BeforeValidator(normalize_symbol)]
Source = Literal["demo", "csv", "baostock"]
Action = Literal["watch", "buy", "hold", "reduce", "sell", "avoid"]


class WatchInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    symbol: Symbol
    name: str = Field(min_length=1, max_length=80)
    sector: str = Field(default="", max_length=80)
    note: str = Field(default="", max_length=500)


class Watch(WatchInput):
    last_close: float | None
    change_pct: float | None
    last_date: date | None
    source: Source | None


class DecisionInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    symbol: Symbol
    action: Action
    thesis: str = Field(min_length=1, max_length=5000)
    decision_date: date = Field(default_factory=market_today)
    price: Decimal | None = Field(default=None, gt=0, max_digits=16, decimal_places=4)

    @field_validator("decision_date")
    @classmethod
    def validate_decision_date(cls, value):
        if value > market_today():
            raise ValueError("决策日期不得晚于今天")
        return value


class Decision(BaseModel):
    id: int
    symbol: str
    name: str
    action: Action
    thesis: str
    decision_date: date
    price: float | None
    created_at: datetime


class Bar(BaseModel):
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int


class PriceHistory(BaseModel):
    symbol: str
    source: Source | None
    bars: list[Bar]
    latest_date: date | None


class PriceImport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: Symbol
    csv: str = Field(min_length=1, max_length=1_000_000)


class ImportResult(BaseModel):
    symbol: str
    imported: int
    latest_date: date
    source: Source


class DataStatus(BaseModel):
    watchlist_count: int
    csv_count: int
    demo_count: int
    baostock_count: int
    missing_count: int
    latest_date: date | None
    latest_csv_date: date | None
    latest_baostock_date: date | None
    last_check_at: datetime | None
    last_sync_at: datetime | None
    baostock_enabled: bool


class Dashboard(BaseModel):
    watchlist: list[Watch]
    decisions: list[Decision]
    data: DataStatus
