from datetime import date, timedelta
from decimal import Decimal
from random import Random


DEMO_STOCKS = (
    ("600519.SH", "贵州茅台", "食品饮料", 1475.00, 3_100_000),
    ("300750.SZ", "宁德时代", "电力设备", 233.90, 22_000_000),
    ("600036.SH", "招商银行", "银行", 41.00, 39_000_000),
    ("002594.SZ", "比亚迪", "汽车", 279.50, 17_000_000),
    ("601318.SH", "中国平安", "非银金融", 54.33, 42_000_000),
)


def demo_bars(symbol, starting_price, typical_volume):
    rng = Random(f"sickle-demo:{symbol}")
    first_day = date(2026, 4, 1)
    last_day = date(2026, 11, 30)
    previous_close = starting_price

    # This is a fixed synthetic weekday series for testing the UI and workflows.
    for offset in range((last_day - first_day).days + 1):
        trading_day = first_day + timedelta(days=offset)
        if trading_day.weekday() >= 5:
            continue
        open_price = previous_close * (1 + rng.uniform(-0.008, 0.008))
        close_price = open_price * (1 + rng.gauss(0.0006, 0.014))
        high = max(open_price, close_price) * (1 + rng.uniform(0.002, 0.014))
        low = min(open_price, close_price) * (1 - rng.uniform(0.002, 0.014))
        prices = [Decimal(f"{price:.2f}") for price in (open_price, high, low, close_price)]
        volume = round(typical_volume * rng.uniform(0.50, 1.65))
        yield (symbol, trading_day, *prices, volume)
        previous_close = close_price


def seed_watchlist(db, *, with_demo):
    with db.cursor() as cursor:
        for symbol, name, sector, initial_price, typical_volume in DEMO_STOCKS:
            cursor.execute("INSERT INTO stocks (symbol, name, sector) VALUES (%s, %s, %s)", (symbol, name, sector))
            cursor.execute("INSERT INTO watchlist (symbol) VALUES (%s)", (symbol,))
            if with_demo:
                cursor.executemany(
                    """
                    INSERT INTO price_bars (symbol, trade_date, open, high, low, close, volume, source)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'demo')
                    """,
                    demo_bars(symbol, initial_price, typical_volume),
                )
