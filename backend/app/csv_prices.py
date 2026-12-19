import csv
import io
import re
from datetime import date
from decimal import Decimal

from app.schemas import market_today


CSV_COLUMNS = ("date", "open", "high", "low", "close", "volume")
MAX_ROWS = 10_000
MAX_VOLUME = 9_007_199_254_740_991


def parse_price(value):
    if not re.fullmatch(r"[0-9]{1,12}(\.[0-9]{1,4})?", value):
        raise ValueError("价格最多 12 位整数、4 位小数")
    amount = Decimal(value)
    if amount <= 0:
        raise ValueError("价格必须大于 0")
    return amount


def parse_bars(csv_text):
    reader = csv.reader(io.StringIO(csv_text.removeprefix("\ufeff"), newline=""), strict=True)
    try:
        return read_bars(reader)
    except csv.Error as error:
        raise ValueError(f"第 {reader.line_num} 行的 CSV 格式无效") from error


def read_bars(reader):
    header = tuple(field.strip().lower() for field in next(reader, []))
    if len(header) != len(CSV_COLUMNS) or set(header) != set(CSV_COLUMNS):
        raise ValueError("CSV 表头须包含 date,open,high,low,close,volume")

    indices = [header.index(column) for column in CSV_COLUMNS]
    bars = {}
    today = market_today()
    for row in reader:
        if not row or all(not field.strip() for field in row):
            continue
        if len(bars) >= MAX_ROWS:
            raise ValueError(f"每次最多导入 {MAX_ROWS} 条日线")
        try:
            trade_date, values = read_bar(row, indices, today)
            if trade_date in bars:
                raise ValueError("日期重复")
            bars[trade_date] = values
        except ValueError as error:
            raise ValueError(f"第 {reader.line_num} 行：{error}") from error

    if not bars:
        raise ValueError("CSV 未包含日线数据")
    return bars


def read_bar(row, indices, today):
    if len(row) != len(CSV_COLUMNS):
        raise ValueError("列数与表头不符")
    day, open_text, high_text, low_text, close_text, volume_text = (row[index].strip() for index in indices)
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
            raise ValueError
        trade_date = date.fromisoformat(day)
    except ValueError as error:
        raise ValueError("日期格式应为 YYYY-MM-DD") from error
    if trade_date > today:
        raise ValueError("交易日期不得晚于今天")

    open_price, high, low, close = map(parse_price, (open_text, high_text, low_text, close_text))
    if high < max(open_price, close) or low > min(open_price, close):
        raise ValueError("最高价和最低价必须涵盖开盘价和收盘价")
    if not re.fullmatch(r"[0-9]{1,16}", volume_text) or int(volume_text) > MAX_VOLUME:
        raise ValueError("成交量必须是有效的非负整数（股）")
    return trade_date, (open_price, high, low, close, int(volume_text))
