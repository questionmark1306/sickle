import io
import json
import socket
import subprocess
import sys
from contextlib import redirect_stdout
from dataclasses import dataclass
from datetime import date, timedelta

from app.csv_prices import parse_price
from app.market_feed import FETCH_TIMEOUT_SECONDS, MAX_LOOKBACK_DAYS
from app.schemas import market_today


class PaperCalendarError(Exception):
    """A failed or unusable exchange calendar request."""


@dataclass(frozen=True)
class SessionCalendar:
    open_dates: list[date]
    calendar_through: date | None
    latest_quote_date: date | None


def fetch_open_dates(start: date, end: date) -> list[date]:
    return _fetch_calendar(start, end, settled_through=None).open_dates


def fetch_session_calendar(start: date, end: date, *, settled_through: date) -> SessionCalendar:
    """Return published sessions and the latest available, eligible Shanghai index bar."""
    if settled_through > market_today():
        raise PaperCalendarError("行情确认截止日期不得晚于今天")
    return _fetch_calendar(start, end, settled_through=settled_through)


def _fetch_calendar(start: date, end: date, *, settled_through: date | None) -> SessionCalendar:
    if not 0 <= (end - start).days <= MAX_LOOKBACK_DAYS:
        raise PaperCalendarError("请检查交易日历日期范围，跨度最多 730 天")

    args = [sys.executable, "-B", "-m", "app.paper_calendar", str(start), str(end)]
    if settled_through is not None:
        args.append(str(min(end, settled_through)))
    try:
        process = subprocess.run(
            args,
            capture_output=True,
            timeout=FETCH_TIMEOUT_SECONDS,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise PaperCalendarError("BaoStock 交易日历或指数行情查询超时，请稍后重试") from error
    except OSError as error:
        raise PaperCalendarError("无法启动交易日历查询，请检查后台服务") from error
    if process.returncode != 0:
        raise PaperCalendarError("交易日历查询进程异常，请检查后台服务日志")

    try:
        payload = json.loads(process.stdout)
        if "error" in payload:
            raise PaperCalendarError(payload["error"])
        return _normalize(payload["calendar"], payload["quotes"], start, end, settled_through)
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise PaperCalendarError("BaoStock 返回的交易日历或指数行情格式异常，请稍后重试") from error


def _normalize(calendar, quotes, start, end, settled_through):
    open_dates = []
    calendar_through = None
    for raw_day, is_open in calendar:
        day = date.fromisoformat(raw_day)
        expected_day = start if calendar_through is None else calendar_through + timedelta(days=1)
        if day != expected_day or day > end or is_open not in ("0", "1"):
            raise ValueError("invalid calendar coverage")
        if is_open == "1":
            open_dates.append(day)
        calendar_through = day

    quote_dates = []
    for raw_day, close, trade_status in quotes:
        day = date.fromisoformat(raw_day)
        if settled_through is None or day > settled_through or trade_status != "1":
            raise ValueError("ineligible index bar")
        parse_price(close)
        quote_dates.append(day)

    latest_quote_date = quote_dates[-1] if quote_dates else None
    if latest_quote_date is not None and quote_dates != [day for day in open_dates if day <= latest_quote_date]:
        raise ValueError("index bars do not cover the calendar prefix")
    return SessionCalendar(open_dates, calendar_through, latest_quote_date)


def _read_rows(result, failure):
    rows = []
    while result.error_code == "0" and result.next():
        rows.append(result.get_row_data())
        if len(rows) > MAX_LOOKBACK_DAYS + 1:
            raise PaperCalendarError(failure)
    if result.error_code != "0":
        raise PaperCalendarError(failure)
    return rows


def _query(start: str, end: str, quote_end: str | None = None):
    import baostock

    socket.setdefaulttimeout(6)
    login = baostock.login()
    if login.error_code != "0":
        raise PaperCalendarError("无法连接 BaoStock，请检查服务网络或稍后重试")

    try:
        calendar = _read_rows(
            baostock.query_trade_dates(start_date=start, end_date=end),
            "BaoStock 交易日历查询失败，请稍后重试",
        )
        quotes = []
        if calendar and quote_end is not None and quote_end >= start:
            quotes = _read_rows(
                baostock.query_history_k_data_plus(
                    "sh.000001",
                    "date,close,tradestatus",
                    start_date=start,
                    end_date=min(quote_end, calendar[-1][0]),
                    frequency="d",
                    adjustflag="3",
                ),
                "BaoStock 上证指数日线查询失败，请稍后重试",
            )
        return {"calendar": calendar, "quotes": quotes}
    finally:
        baostock.logout()


if __name__ == "__main__":
    try:
        # Keep SDK diagnostics out of the protocol with the parent process.
        with redirect_stdout(io.StringIO()):
            result = _query(*sys.argv[1:])
        print(json.dumps(result))
    except PaperCalendarError as error:
        print(json.dumps({"error": str(error)}))
