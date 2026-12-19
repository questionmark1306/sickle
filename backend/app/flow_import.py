import csv
import io
import re
from datetime import date
from decimal import Decimal

from app.schemas import market_today, normalize_symbol


REQUIRED_COLUMNS = frozenset({"symbol", "trade_date", "net_amount"})
OPTIONAL_COLUMNS = frozenset({"main_net_amount"})
MAX_ROWS = 10_000


def parse_amount(value):
    if not re.fullmatch(r"[+-]?[0-9]{1,14}(?:\.[0-9]{1,2})?", value):
        raise ValueError("净额须为人民币元，可为负数，最多 14 位整数及 2 位小数")
    return Decimal(value)


def read_row(row, today):
    symbol = normalize_symbol(row["symbol"])
    raw_date = row["trade_date"]
    try:
        day = date.fromisoformat(raw_date)
        if day.isoformat() != raw_date:
            raise ValueError
    except ValueError as error:
        raise ValueError("trade_date 格式须为 YYYY-MM-DD") from error
    if day > today or day.weekday() >= 5:
        raise ValueError("交易日期须为截至今天的工作日")
    net = parse_amount(row["net_amount"])
    main_text = row.get("main_net_amount", "")
    main = parse_amount(main_text) if main_text else None
    return symbol, day, net, main


def parse_net_csv(csv_text):
    reader = csv.reader(io.StringIO(csv_text.removeprefix("\ufeff"), newline=""), strict=True)
    try:
        return read_rows(reader)
    except csv.Error as error:
        raise ValueError(f"第 {reader.line_num} 行 CSV 格式错误") from error


def read_rows(reader):
    header = [field.strip().lower() for field in next(reader, [])]
    columns = set(header)
    if len(header) != len(columns) or not REQUIRED_COLUMNS <= columns <= REQUIRED_COLUMNS | OPTIONAL_COLUMNS:
        raise ValueError("CSV 须包含 symbol,trade_date,net_amount，可附加 main_net_amount")

    today = market_today()
    rows = {}
    for row in reader:
        if not row or all(not item.strip() for item in row):
            continue
        if len(rows) >= MAX_ROWS:
            raise ValueError(f"单次导入最多 {MAX_ROWS} 行")
        if len(row) != len(header):
            raise ValueError(f"第 {reader.line_num} 行列数与表头不符")
        try:
            symbol, day, net, main = read_row(dict(zip(header, (field.strip() for field in row))), today)
            if (symbol, day) in rows:
                raise ValueError("同一证券代码和交易日期重复")
        except ValueError as error:
            raise ValueError(f"第 {reader.line_num} 行：{error}") from error
        rows[(symbol, day)] = (symbol, day, net, main)

    if not rows:
        raise ValueError("CSV 未包含资金数据")
    return list(rows.values())
