import io
import json
import socket
import subprocess
import sys
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal, InvalidOperation

from app.csv_prices import MAX_VOLUME
from app.market_feed import FETCH_TIMEOUT_SECONDS, MarketFeedError, supports_market_feed


def fetch_turnover(symbol, start, end):
    if not supports_market_feed(symbol) or end < start:
        raise MarketFeedError("成交数据查询范围无效")
    code, exchange = symbol.split(".")
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-m", "app.flow_feed", f"{exchange.lower()}.{code}", str(start), str(end)],
            capture_output=True, timeout=FETCH_TIMEOUT_SECONDS, encoding="utf-8", errors="replace", check=True,
        )
        payload = json.loads(result.stdout)
        if "error" in payload:
            raise MarketFeedError(payload["error"])
        rows = normalize(payload["rows"], start, end)
    except subprocess.TimeoutExpired as error:
        raise MarketFeedError("BaoStock 成交数据查询超时") from error
    except (ValueError, TypeError, KeyError, InvalidOperation, OSError, subprocess.CalledProcessError) as error:
        raise MarketFeedError("BaoStock 成交数据响应异常") from error
    if not rows:
        raise MarketFeedError("查询区间暂无成交数据")
    return rows


def normalize(raw_rows, start, end):
    rows = []
    seen = set()
    for raw_date, raw_amount, raw_turn, raw_pct, raw_volume, status in raw_rows:
        day = date.fromisoformat(raw_date)
        if not start <= day <= end or day in seen or status not in {"0", "1"}:
            raise ValueError("invalid BaoStock turnover date or trade status")
        seen.add(day)
        if status == "0":
            continue
        amount, change = Decimal(raw_amount), Decimal(raw_pct)
        turnover = Decimal(raw_turn) if raw_turn else None
        volume = int(raw_volume)
        if (not amount.is_finite() or not 0 <= amount < 10**14 or not 0 <= volume <= MAX_VOLUME
                or not change.is_finite() or abs(change) >= 10**5
                or (turnover is not None and (not turnover.is_finite() or not 0 <= turnover < 10**5))):
            raise ValueError("invalid BaoStock turnover values")
        rows.append((day, amount, turnover, change, volume))
    return sorted(rows)


def query(code, start, end):
    import baostock

    socket.setdefaulttimeout(6)
    login = baostock.login()
    if login.error_code != "0":
        raise MarketFeedError("无法连接 BaoStock")
    try:
        result = baostock.query_history_k_data_plus(
            code, "date,amount,turn,pctChg,volume,tradestatus",
            start_date=start, end_date=end, frequency="d", adjustflag="3",
        )
        rows = []
        while result.error_code == "0" and result.next():
            rows.append(result.get_row_data())
            if len(rows) > 180:
                raise MarketFeedError("BaoStock 返回的成交数据超出预期")
        if result.error_code != "0":
            raise MarketFeedError("BaoStock 成交数据查询失败")
        return rows
    finally:
        baostock.logout()


if __name__ == "__main__":
    try:
        with redirect_stdout(io.StringIO()):
            rows = query(*sys.argv[1:])
        print(json.dumps({"rows": rows}, ensure_ascii=True))
    except MarketFeedError as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=True))
