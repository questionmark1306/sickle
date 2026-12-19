import json
import subprocess
import sys
from datetime import date

from app.csv_prices import read_bar
from app.market_feed import (
    FETCH_TIMEOUT_SECONDS,
    MAX_LOOKBACK_DAYS,
    MarketBar,
    MarketFeedError,
    supports_market_feed,
)
from app.schemas import market_today


def fetch_paper_quotes(
    symbol: str, *, start_date: date, end_date: date
) -> tuple[list[MarketBar], set[date]]:
    """Return valid BaoStock bars and separately identified full-day suspensions."""
    if not supports_market_feed(symbol):
        raise MarketFeedError("BaoStock 模拟行情支持沪深证券")
    if end_date > market_today() or not 0 <= (end_date - start_date).days <= MAX_LOOKBACK_DAYS:
        raise MarketFeedError("请查询截至今天的日期，日期跨度最多 730 天")

    code, exchange = symbol.split(".")
    try:
        process = subprocess.run(
            [
                sys.executable, "-B", "-m", "app.market_feed", f"{exchange.lower()}.{code}",
                str(start_date), str(end_date),
            ],
            capture_output=True,
            timeout=FETCH_TIMEOUT_SECONDS,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise MarketFeedError("BaoStock 模拟行情请求超时，请稍后重试") from error
    except OSError as error:
        raise MarketFeedError("无法启动模拟行情采集，请检查后台服务") from error
    if process.returncode != 0:
        raise MarketFeedError("模拟行情采集进程异常，请检查后台服务日志")

    try:
        payload = json.loads(process.stdout)
        if "error" in payload:
            raise MarketFeedError(payload["error"])
        return _normalize(payload["rows"], start_date, end_date)
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise MarketFeedError("BaoStock 返回的模拟行情格式异常，请稍后重试") from error


def _normalize(rows, start, end):
    bars = {}
    suspensions = set()
    for row in rows:
        raw_day, *_, status = row
        if len(row) != 7 or status not in ("0", "1"):
            raise ValueError("invalid quote fields")
        day = date.fromisoformat(raw_day)
        if raw_day != day.isoformat() or not start <= day <= end or day in bars or day in suspensions:
            raise ValueError("invalid quote date")
        if status == "0":
            suspensions.add(day)
            continue
        _, bars[day] = read_bar(row[:6], range(6), end)
    return [(day, *bars[day]) for day in sorted(bars)], suspensions
