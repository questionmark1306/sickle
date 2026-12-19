import io
import json
import re
import socket
import subprocess
import sys
from contextlib import redirect_stdout
from datetime import date, timedelta
from decimal import Decimal

from app.csv_prices import read_bar
from app.schemas import market_today


LOOKBACK_DAYS = 550
MAX_LOOKBACK_DAYS = 730
FETCH_TIMEOUT_SECONDS = 15
MarketBar = tuple[date, Decimal, Decimal, Decimal, Decimal, int]


class MarketFeedError(Exception):
    """A failed or unusable BaoStock history request."""


def supports_market_feed(symbol: str) -> bool:
    return re.fullmatch(r"[0-9]{6}\.(SH|SZ)", symbol) is not None


def fetch_market_bars(
    symbol: str, *, start_date: date | None = None, end_date: date | None = None
) -> list[MarketBar]:
    if not supports_market_feed(symbol):
        raise MarketFeedError("BaoStock 支持沪深证券，北交所日线请通过 CSV 导入")

    today = market_today()
    end = end_date or today
    start = start_date or end - timedelta(days=LOOKBACK_DAYS)
    if end > today or not 0 <= (end - start).days <= MAX_LOOKBACK_DAYS:
        raise MarketFeedError("请查询截至今天的日期，日期跨度最多 730 天")

    code, exchange = symbol.split(".")
    # BaoStock keeps one process-global session and its receive loop can stall.
    # An isolated child bounds wall-clock time and keeps concurrent requests independent.
    try:
        process = subprocess.run(
            [sys.executable, "-B", "-m", "app.market_feed", f"{exchange.lower()}.{code}", str(start), str(end)],
            capture_output=True,
            timeout=FETCH_TIMEOUT_SECONDS,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise MarketFeedError("BaoStock 请求超时，请稍后重试或通过 CSV 导入") from error
    except OSError as error:
        raise MarketFeedError("无法启动 BaoStock 采集，请检查后台服务") from error

    if process.returncode != 0:
        raise MarketFeedError("BaoStock 采集进程异常，请检查后台服务日志")
    try:
        payload = json.loads(process.stdout)
    except json.JSONDecodeError as error:
        raise MarketFeedError("BaoStock 返回无法读取的数据，请稍后重试") from error
    if "error" in payload:
        raise MarketFeedError(payload["error"])

    bars = _normalize_rows(payload["rows"], start, end)
    if not bars:
        raise MarketFeedError("BaoStock 未返回有效日线，请检查代码或通过 CSV 导入")
    return bars


def _normalize_rows(rows: list[list[str]], start: date, end: date) -> list[MarketBar]:
    bars = {}
    for row in rows:
        if len(row) != 7:
            raise MarketFeedError("BaoStock 返回的日线列数异常，请稍后重试")
        if row[-1] == "0" or any(not value.strip() for value in row[1:6]):
            continue
        if row[-1] != "1":
            raise MarketFeedError("BaoStock 返回的交易状态无效，请稍后重试")

        try:
            day, values = read_bar(row[:6], range(6), end)
        except ValueError as error:
            raise MarketFeedError(f"BaoStock 日线格式错误（{error}），请稍后重试") from error
        if day < start or day in bars:
            raise MarketFeedError("BaoStock 返回的日期重复或超出查询范围，请稍后重试")
        bars[day] = values
    return [(day, *bars[day]) for day in sorted(bars)]


def _fetch_rows(code: str, start: str, end: str) -> list[list[str]]:
    import baostock

    socket.setdefaulttimeout(6)
    login = baostock.login()
    if login.error_code != "0":
        raise MarketFeedError("无法连接 BaoStock，请检查服务网络或稍后重试")

    try:
        result = baostock.query_history_k_data_plus(
            code,
            "date,open,high,low,close,volume,tradestatus",
            start_date=start,
            end_date=end,
            frequency="d",
            adjustflag="3",
        )
        rows = []
        while result.error_code == "0" and result.next():
            rows.append(result.get_row_data())
            if len(rows) > MAX_LOOKBACK_DAYS + 1:
                raise MarketFeedError("BaoStock 返回的数据超出预期，请稍后重试")
        if result.error_code != "0":
            raise MarketFeedError("BaoStock 查询失败，请检查代码或稍后重试")
        return rows
    finally:
        baostock.logout()


if __name__ == "__main__":
    try:
        with redirect_stdout(io.StringIO()):
            rows = _fetch_rows(*sys.argv[1:])
        print(json.dumps({"rows": rows}))
    except MarketFeedError as error:
        print(json.dumps({"error": str(error)}))
