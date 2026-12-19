"""Read-only access to Eastmoney's public web quote endpoints.

This is an unofficial web-data adapter. Keep retrieval time separate from each
quote's vendor timestamp, and do not treat the source's estimated flow as an
exchange-reported investor identity or execution record.
"""

import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Literal


SOURCE_TAG = "eastmoney_public_web"
QUOTE_URL = "https://push2.eastmoney.com/api/qt/clist/get"
BOARD_MEMBERS_URL = "https://push2.eastmoney.com/api/qt/clist/get"
DEFAULT_TIMEOUT_SECONDS = 4
MAX_PAGE_SIZE = 1000
MAX_TOTAL_ROWS = 10_000
CHINA_TZ = timezone(timedelta(hours=8))
QUOTE_FIELDS = (
    "f12,f13,f14,f2,f3,f4,f5,f6,f8,f10,f62,f124,f184,f104,f105,f106,f107,f128,f140"
)
STOCK_UNIVERSE = "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"
PSEUDO_BOARD_PREFIXES = ("昨日", "昨日涨停", "昨日首板", "昨日连板", "昨日炸板")
NON_THEME_BOARD_NAMES = {"深证100R", "上证50", "沪深300", "中证500", "中证1000", "科创50"}
SYMBOL_RE = re.compile(r"[0-9]{6}")
BOARD_RE = re.compile(r"BK[0-9]{4}")


class MarketDataUnavailable(Exception):
    """The public market endpoint was unavailable or returned unsafe data."""


@dataclass(frozen=True)
class StockQuote:
    symbol: str
    name: str
    close: Decimal
    pct_change: Decimal
    change: Decimal
    volume_shares: int
    amount_cny: Decimal
    turnover_pct: Decimal | None
    volume_ratio: Decimal | None
    estimated_main_flow_cny: Decimal | None
    estimated_main_flow_pct: Decimal | None
    vendor_time: datetime | None
    source: str = SOURCE_TAG


@dataclass(frozen=True)
class BoardQuote:
    code: str
    name: str
    close: Decimal | None
    pct_change: Decimal | None
    change: Decimal | None
    amount_cny: Decimal | None
    turnover_pct: Decimal | None
    estimated_main_flow_cny: Decimal | None
    estimated_main_flow_pct: Decimal | None
    advancing_count: int | None
    declining_count: int | None
    limit_up_count: int | None
    limit_down_count: int | None
    leader_symbol: str | None
    leader_name: str | None
    vendor_time: datetime | None
    source: str = SOURCE_TAG


@dataclass(frozen=True)
class Snapshot:
    retrieved_at: datetime
    latest_vendor_time: datetime | None
    total_reported: int
    rejected_rows: int
    rows: tuple[StockQuote, ...]
    source: str = SOURCE_TAG


@dataclass(frozen=True)
class BoardSnapshot:
    retrieved_at: datetime
    latest_vendor_time: datetime | None
    board_type: str
    total_reported: int
    excluded_board_names: tuple[str, ...]
    rows: tuple[BoardQuote, ...]
    source: str = SOURCE_TAG


@dataclass(frozen=True)
class BoardConstituents:
    retrieved_at: datetime
    board_code: str
    board_name: str
    total_reported: int
    rows: tuple[StockQuote, ...]
    source: str = SOURCE_TAG


def fetch_market_snapshot(
    *,
    expected_quote_date: date | None = None,
    page_size: int = MAX_PAGE_SIZE,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> Snapshot:
    """Fetch a paged Shanghai/Shenzhen A-share live snapshot.

    Eastmoney does not include a single session date for the page. The adapter
    returns the retrieval timestamp and per-row field ``f124`` quote timestamp.
    The optional expected date lets callers reject stale snapshots without
    deriving a date from wall-clock retrieval time.
    """
    _validate_page_size(page_size)
    payloads = _fetch_all_pages(
        STOCK_UNIVERSE,
        fields=QUOTE_FIELDS,
        sort_field="f3",
        page_size=page_size,
        timeout_seconds=timeout_seconds,
    )
    received_at = _now_china()
    rows: list[StockQuote] = []
    rejected_rows = 0
    for payload in payloads:
        for raw in payload["data"]["diff"]:
            try:
                rows.append(_stock_quote(raw))
            except (ValueError, KeyError, TypeError, InvalidOperation):
                rejected_rows += 1

    _check_rejection_rate(rejected_rows, sum(len(p["data"]["diff"]) for p in payloads))
    if not rows:
        raise MarketDataUnavailable("东方财富未返回有效的沪深股票快照")
    _check_expected_date([row.vendor_time for row in rows], expected_quote_date)
    return Snapshot(
        retrieved_at=received_at,
        latest_vendor_time=_latest_time(row.vendor_time for row in rows),
        total_reported=payloads[0]["data"]["total"],
        rejected_rows=rejected_rows,
        rows=tuple(sorted(rows, key=lambda row: row.symbol)),
    )


def fetch_boards(
    board_type: Literal["industry", "concept"],
    *,
    top_n: int = 20,
    rank_by: Literal["pct_change", "estimated_main_flow_cny"] = "pct_change",
    expected_quote_date: date | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> BoardSnapshot:
    """Return active industry or concept boards ranked by return or vendor flow."""
    if board_type not in ("industry", "concept"):
        raise ValueError("board_type must be industry or concept")
    if rank_by not in ("pct_change", "estimated_main_flow_cny"):
        raise ValueError("unsupported board ranking")
    if not 1 <= top_n <= 100:
        raise ValueError("top_n must be from 1 to 100")

    fs = "m:90+t:2" if board_type == "industry" else "m:90+t:3"
    payload = _request_page(
        fs,
        fields=QUOTE_FIELDS,
        sort_field="f3" if rank_by == "pct_change" else "f62",
        page=1,
        page_size=MAX_PAGE_SIZE,
        timeout_seconds=timeout_seconds,
    )
    _validate_payload(payload)
    received_at = _now_china()
    total = payload["data"]["total"]
    raw_rows = payload["data"]["diff"]
    if total > MAX_PAGE_SIZE:
        raise MarketDataUnavailable("东方财富板块数超过当前单页上限")

    valid_rows: list[BoardQuote] = []
    excluded_names = []
    for raw in raw_rows:
        try:
            board = _board_quote(raw)
        except (ValueError, KeyError, TypeError, InvalidOperation):
            continue
        if _is_non_theme_board(board.name):
            excluded_names.append(board.name)
            continue
        valid_rows.append(board)

    if len(valid_rows) < top_n:
        raise MarketDataUnavailable("东方财富返回的有效板块不足，无法生成排行榜")
    _check_expected_date([row.vendor_time for row in valid_rows], expected_quote_date)
    valid_rows.sort(
        key=lambda row: getattr(row, rank_by) if getattr(row, rank_by) is not None else Decimal("-Infinity"),
        reverse=True,
    )
    return BoardSnapshot(
        retrieved_at=received_at,
        latest_vendor_time=_latest_time(row.vendor_time for row in valid_rows),
        board_type=board_type,
        total_reported=total,
        excluded_board_names=tuple(sorted(set(excluded_names))),
        rows=tuple(valid_rows[:top_n]),
    )


def fetch_board_constituents(
    board_code: str,
    *,
    board_name: str | None = None,
    limit: int = 100,
    offset: int = 0,
    expected_quote_date: date | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> BoardConstituents:
    """Fetch current members for a board returned by ``fetch_boards``.

    The endpoint returns current membership. It must not be used as historical
    point-in-time membership in a backtest.
    """
    if not BOARD_RE.fullmatch(board_code):
        raise ValueError("board_code must look like BK0900")
    if not 1 <= limit <= MAX_PAGE_SIZE or offset < 0:
        raise ValueError("limit or offset is outside the supported range")

    payload = _request_page(
        f"b:{board_code}",
        fields=QUOTE_FIELDS,
        sort_field="f62",
        page=(offset // limit) + 1,
        page_size=limit,
        timeout_seconds=timeout_seconds,
    )
    _validate_payload(payload)
    received_at = _now_china()
    total = payload["data"]["total"]
    raw_rows = payload["data"]["diff"]
    if offset % limit:
        raise ValueError("offset must be a multiple of limit")

    rows = []
    for raw in raw_rows:
        try:
            rows.append(_stock_quote(raw))
        except (ValueError, KeyError, TypeError, InvalidOperation):
            continue
    if raw_rows and not rows:
        raise MarketDataUnavailable("东方财富未返回有效的板块成分股")
    _check_expected_date([row.vendor_time for row in rows], expected_quote_date)
    return BoardConstituents(
        retrieved_at=received_at,
        board_code=board_code,
        board_name=(board_name or "").strip() or board_code,
        total_reported=total,
        rows=tuple(rows),
    )


def _fetch_all_pages(fs, *, fields, sort_field, page_size, timeout_seconds):
    first = _request_page(fs, fields, sort_field, 1, page_size, timeout_seconds)
    _validate_payload(first)
    total = first["data"]["total"]
    if total > MAX_TOTAL_ROWS:
        raise MarketDataUnavailable("东方财富股票数量超过当前安全上限")

    pages = [first]
    for page in range(2, math.ceil(total / page_size) + 1):
        payload = _request_page(fs, fields, sort_field, page, page_size, timeout_seconds)
        _validate_payload(payload)
        if payload["data"]["total"] != total:
            raise MarketDataUnavailable("东方财富股票列表在翻页期间发生变化，请重试")
        pages.append(payload)
    return pages


def _request_page(fs, fields, sort_field, page, page_size, timeout_seconds):
    params = {
        "pn": page,
        "pz": page_size,
        "po": 1,
        "np": 1,
        "fid": sort_field,
        "fs": fs,
        "fields": fields,
    }
    web_token = os.getenv("SICKLE_EASTMONEY_WEB_TOKEN")
    if web_token:
        params["ut"] = web_token
    query = urllib.parse.urlencode(params, safe=":,!")
    request = urllib.request.Request(
        f"{QUOTE_URL}?{query}",
        headers={
            "Accept": "application/json",
            "Referer": "https://quote.eastmoney.com/",
            "User-Agent": "Mozilla/5.0 (compatible; sickle/0.1)",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            if response.status != 200:
                raise MarketDataUnavailable("东方财富行情接口返回异常状态")
            body = response.read(8 * 1024 * 1024 + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise MarketDataUnavailable("东方财富行情暂不可用，请稍后重试") from error
    if len(body) > 8 * 1024 * 1024:
        raise MarketDataUnavailable("东方财富行情响应超过安全大小限制")
    try:
        return json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise MarketDataUnavailable("东方财富行情响应不是有效 JSON") from error


def _validate_payload(payload):
    if not isinstance(payload, dict) or payload.get("rc") != 0:
        raise MarketDataUnavailable("东方财富行情接口返回失败")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise MarketDataUnavailable("东方财富行情接口没有返回数据")
    total = data.get("total")
    diff = data.get("diff")
    if isinstance(total, bool) or not isinstance(total, int) or not 0 <= total <= MAX_TOTAL_ROWS:
        raise MarketDataUnavailable("东方财富行情总数无效")
    if not isinstance(diff, list) or len(diff) > MAX_PAGE_SIZE:
        raise MarketDataUnavailable("东方财富行情行集无效")


def _stock_quote(raw):
    code = raw.get("f12")
    name = raw.get("f14")
    market = _integer(raw.get("f13"))
    if not isinstance(code, str) or not SYMBOL_RE.fullmatch(code) or not isinstance(name, str) or not name.strip():
        raise ValueError("missing stock identity")
    if market not in (0, 1):
        raise ValueError("unsupported exchange")
    if market == 1:
        exchange = "SH"
    elif code.startswith(("4", "8", "9")):
        exchange = "BJ"
    else:
        exchange = "SZ"
    timestamp = _vendor_time(raw.get("f124"))
    if timestamp is None:
        raise ValueError("missing vendor timestamp")
    close = _scaled(raw.get("f2"), 100, nonnegative=True)
    pct_change = _scaled(raw.get("f3"), 100, nullable=True)
    change = _scaled(raw.get("f4"), 100, nullable=True)
    amount = _scaled(raw.get("f6"), 1, nonnegative=True)
    volume_hands = _integer(raw.get("f5"))
    if volume_hands < 0:
        raise ValueError("negative volume")
    return StockQuote(
        symbol=f"{code}.{exchange}",
        name=name.strip(),
        close=close,
        pct_change=pct_change,
        change=change,
        volume_shares=volume_hands * 100,
        amount_cny=amount,
        turnover_pct=_scaled(raw.get("f8"), 100, nullable=True, nonnegative=True),
        volume_ratio=_scaled(raw.get("f10"), 100, nullable=True, nonnegative=True),
        estimated_main_flow_cny=_scaled(raw.get("f62"), 1, nullable=True),
        estimated_main_flow_pct=_scaled(raw.get("f184"), 100, nullable=True),
        vendor_time=timestamp,
    )


def _board_quote(raw):
    code = raw.get("f12")
    name = raw.get("f14")
    if not isinstance(code, str) or not BOARD_RE.fullmatch(code) or not isinstance(name, str) or not name.strip():
        raise ValueError("missing board identity")
    leader_code = raw.get("f140")
    leader_symbol = None
    if isinstance(leader_code, str) and SYMBOL_RE.fullmatch(leader_code):
        leader_symbol = f"{leader_code}.{_exchange_for_code(leader_code)}"
    return BoardQuote(
        code=code,
        name=name.strip(),
        close=_optional_scale(raw.get("f2"), 1000, nonnegative=True),
        pct_change=_optional_scale(raw.get("f3"), 100),
        change=_optional_scale(raw.get("f4"), 1000),
        amount_cny=_optional_scale(raw.get("f6"), 1, nonnegative=True),
        turnover_pct=_optional_scale(raw.get("f8"), 100, nonnegative=True),
        estimated_main_flow_cny=_optional_scale(raw.get("f62"), 1),
        estimated_main_flow_pct=_optional_scale(raw.get("f184"), 100),
        advancing_count=_optional_integer(raw.get("f104"), nonnegative=True),
        declining_count=_optional_integer(raw.get("f105"), nonnegative=True),
        limit_up_count=_optional_integer(raw.get("f106"), nonnegative=True),
        limit_down_count=_optional_integer(raw.get("f107"), nonnegative=True),
        leader_symbol=leader_symbol,
        leader_name=_optional_text(raw.get("f128")),
        vendor_time=_vendor_time(raw.get("f124")),
    )


def _exchange_for_code(code):
    if code.startswith("92") or code.startswith(("4", "8")):
        return "BJ"
    return "SH" if code.startswith(("6", "9")) else "SZ"


def _is_non_theme_board(name):
    return name.startswith(PSEUDO_BOARD_PREFIXES) or name in NON_THEME_BOARD_NAMES or name.endswith("指数")


def _check_expected_date(times, expected_date):
    if expected_date is None:
        return
    dated_times = [value for value in times if value is not None]
    if not dated_times or max(dated_times).date() != expected_date:
        raise MarketDataUnavailable("东方财富行情日期与期望交易日不一致，数据可能尚未更新")


def _check_rejection_rate(rejected, total):
    if total == 0:
        raise MarketDataUnavailable("东方财富股票列表为空")
    if rejected > max(3, int(total * 0.02)):
        raise MarketDataUnavailable("东方财富股票快照包含过多格式异常记录")


def _validate_page_size(page_size):
    if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= MAX_PAGE_SIZE:
        raise ValueError(f"page_size must be from 1 to {MAX_PAGE_SIZE}")


def _latest_time(values):
    actual = [value for value in values if value is not None]
    return max(actual) if actual else None


def _vendor_time(value):
    timestamp = _optional_integer(value, nonnegative=True)
    if timestamp in (None, 0):
        return None
    try:
        result = datetime.fromtimestamp(timestamp, timezone.utc).astimezone(CHINA_TZ)
    except (OverflowError, OSError, ValueError) as error:
        raise ValueError("invalid vendor timestamp") from error
    now = _now_china()
    if result > now + timedelta(minutes=5):
        raise ValueError("future vendor timestamp")
    if result < now - timedelta(days=31):
        raise ValueError("stale vendor timestamp")
    return result


def _optional_text(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _integer(value):
    result = _number(value)
    if result != result.to_integral_value():
        raise ValueError("noninteger numeric field")
    return int(result)


def _optional_integer(value, *, nonnegative=False):
    if value is None or value == "":
        return None
    result = _integer(value)
    if nonnegative and result < 0:
        raise ValueError("negative numeric field")
    return result


def _optional_scale(value, divisor, *, nonnegative=False):
    if value is None or value == "":
        return None
    return _scaled(value, divisor, nonnegative=nonnegative, nullable=True)


def _scaled(value, divisor, *, nullable=False, nonnegative=False):
    if value is None or value == "":
        if nullable:
            return None
        raise ValueError("missing numeric field")
    amount = _number(value)
    if nonnegative and amount < 0:
        raise ValueError("negative numeric field")
    return amount / Decimal(divisor)


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, str)):
        raise ValueError("invalid numeric field")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("nonfinite numeric field")
    try:
        result = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("invalid numeric field") from error
    if not result.is_finite():
        raise ValueError("nonfinite numeric field")
    return result


def _now_china():
    return datetime.now(timezone.utc).astimezone(CHINA_TZ)

