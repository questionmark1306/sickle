from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo


SYMBOLS = ("600519.SH", "600036.SH", "300750.SZ", "002594.SZ")
INITIAL_CASH = Decimal("100000.00")
ALLOCATION = INITIAL_CASH * Decimal("0.30")
MAX_POSITIONS = 3
TARGET_SESSIONS = 20
LOT = 100
COMMISSION_RATE = Decimal("0.00025")
MIN_COMMISSION = Decimal("5.00")
SELL_TAX = Decimal("0.0005")
CENT = Decimal("0.01")
SHANGHAI = ZoneInfo("Asia/Shanghai")


def registration_dates(now: datetime) -> tuple[date, date, date]:
    local = now.astimezone(SHANGHAI)
    today = local.date()
    cutoff = today if local.time() >= time(18) else today - timedelta(days=1)
    earliest = today if local.time() < time(9, 15) else today + timedelta(days=1)
    return today, cutoff, earliest


def money(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def fees(gross: Decimal, *, is_sale: bool = False) -> Decimal:
    commission = max(MIN_COMMISSION, money(gross * COMMISSION_RATE))
    return commission + (money(gross * SELL_TAX) if is_sale else Decimal(0))


def quantity_for(budget: Decimal, price: Decimal) -> int:
    ceiling = min((budget - MIN_COMMISSION), budget / (1 + COMMISSION_RATE))
    if ceiling < price * LOT:
        return 0
    shares = int(ceiling / price / LOT) * LOT
    gross = shares * price
    return shares if gross + fees(gross) <= budget else shares - LOT


@dataclass(frozen=True)
class Bar:
    date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int

    @property
    def fillable(self) -> bool:
        return self.volume > 0 and self.high > self.low


class Quotes:
    def __init__(self, bars_by_symbol, open_dates):
        self.by_symbol = {}
        self.days = {}
        for symbol in SYMBOLS:
            bars = {values[0]: Bar(*values) for values in bars_by_symbol.get(symbol, ()) if values[0] in open_dates}
            self.by_symbol[symbol] = bars
            self.days[symbol] = sorted(bars)

    def bar(self, symbol, day):
        return self.by_symbol[symbol].get(day)

    def closes(self, symbol, day, count):
        days = self.days[symbol]
        end = bisect_right(days, day)
        if end < count or days[end - 1] != day:
            return []
        return [self.by_symbol[symbol][value].close for value in days[end - count : end]]


@dataclass(frozen=True)
class Event:
    date: date
    kind: str
    reason: str
    symbol: str | None = None
    shares: int | None = None
    price: Decimal | None = None
    fees: Decimal | None = None
    realized_pnl: Decimal | None = None


@dataclass(frozen=True)
class Entry:
    symbol: str
    shares: int


@dataclass
class Position:
    symbol: str
    shares: int
    entry_price: Decimal
    entry_date: date
    entry_fees: Decimal
    last_price: Decimal
    pending_exit: str | None = None

    @property
    def market_value(self):
        return money(self.shares * self.last_price)

    @property
    def unrealized_pnl(self):
        return self.market_value - self.shares * self.entry_price - self.entry_fees


@dataclass
class Portfolio:
    cash: Decimal
    positions: dict[str, Position]
    events: list[Event] = field(default_factory=list)

    @property
    def market_value(self):
        return sum((position.market_value for position in self.positions.values()), Decimal(0))


def prepare_entries(quotes, signal_day, entered, slots):
    eligible = []
    events = []
    for symbol in SYMBOLS:
        if symbol in entered:
            continue
        closes = quotes.closes(symbol, signal_day, 21)
        if not closes:
            events.append(Event(signal_day, "skip", "信号日缺少收盘价或可用历史不足 21 条日线", symbol))
            continue

        close = closes[-1]
        average = sum(closes[-20:]) / 20
        change = close / closes[0] - 1
        if close <= average or change <= 0:
            events.append(Event(signal_day, "skip", "收盘价需高于 20 日均线，且 20 日涨幅须为正", symbol, price=close))
            continue

        shares = quantity_for(ALLOCATION, close)
        if not shares:
            events.append(Event(signal_day, "skip", "¥30,000 的单股额度不足以支付 100 股及佣金", symbol, price=close))
            continue
        eligible.append((change, symbol, shares, close))

    entries = []
    for rank, (change, symbol, shares, close) in enumerate(sorted(eligible, key=lambda item: (-item[0], item[1])), start=1):
        if rank > slots:
            events.append(Event(signal_day, "skip", f"20 日涨幅排名第 {rank}，当日剩余持仓名额 {slots}", symbol, price=close))
            continue
        entries.append(Entry(symbol, shares))
        change_pct = money(change * 100)
        reason = f"收盘高于 20 日均线，20 日涨幅 {change_pct}%（第 {rank} 名），拟于下一计划交易日开盘买入"
        events.append(Event(signal_day, "signal", reason, symbol, shares, close))
    return entries, events


def unavailable_reason(bar):
    if bar is None:
        return "缺少该日行情"
    if not bar.volume:
        return "成交量为 0"
    return "全天最高价与最低价相同，无法确认模拟订单可成交"


def fill_entry(portfolio, entry, bar, day):
    if bar is None or not bar.fillable:
        reason = f"本次买入失效：{unavailable_reason(bar)}"
        portfolio.events.append(Event(day, "skip", reason, entry.symbol, entry.shares))
        return

    gross = entry.shares * bar.open
    charge = fees(gross)
    if gross + charge > min(ALLOCATION, portfolio.cash):
        portfolio.events.append(Event(day, "skip", "开盘价使预定股数超出单股额度或可用资金，买入失效", entry.symbol, entry.shares, bar.open))
        return

    portfolio.cash -= gross + charge
    portfolio.positions[entry.symbol] = Position(entry.symbol, entry.shares, bar.open, day, charge, bar.close)
    portfolio.events.append(Event(day, "buy", "按开盘价模拟买入", entry.symbol, entry.shares, bar.open, charge))


def fill_exit(portfolio, position, bar, day, *, at_close):
    if bar is None or not bar.fillable:
        reason = f"{position.pending_exit}；{unavailable_reason(bar)}，延至下一可成交交易日开盘"
        portfolio.events.append(Event(day, "defer", reason, position.symbol, position.shares))
        return

    price = bar.close if at_close else bar.open
    gross = position.shares * price
    charge = fees(gross, is_sale=True)
    realized = gross - charge - position.shares * position.entry_price - position.entry_fees
    portfolio.cash += gross - charge
    del portfolio.positions[position.symbol]
    execution = "收盘价" if at_close else "开盘价"
    portfolio.events.append(Event(day, "sell", f"{position.pending_exit}，按{execution}模拟卖出", position.symbol,
                                  position.shares, price, charge, realized))


def mark_and_signal(portfolio, quotes, position, bar, day):
    if bar is None:
        portfolio.events.append(Event(day, "holding", "缺少收盘价，沿用最近可用收盘价估值", position.symbol))
        return
    position.last_price = bar.close
    if position.pending_exit:
        return

    closes = quotes.closes(position.symbol, day, 20)
    if bar.close <= position.entry_price * Decimal("0.94"):
        position.pending_exit = "收盘价较买入价下跌至少 6%"
    elif closes and bar.close < sum(closes) / 20:
        position.pending_exit = "收盘价跌破 20 日均线"

    if position.pending_exit:
        portfolio.events.append(Event(day, "signal", f"{position.pending_exit}，拟于下一可成交交易日开盘卖出",
                                      position.symbol, position.shares, bar.close))
    else:
        portfolio.events.append(Event(day, "holding", "维持持仓，按当日收盘价估值", position.symbol, position.shares, bar.close))


def trade_session(portfolio, entries, quotes, day, session_number):
    pending_at_open = tuple(symbol for symbol, position in portfolio.positions.items() if position.pending_exit)
    for symbol in pending_at_open:
        position = portfolio.positions[symbol]
        if position.entry_date < day:
            fill_exit(portfolio, position, quotes.bar(symbol, day), day, at_close=False)

    if session_number < TARGET_SESSIONS:
        for entry in entries:
            fill_entry(portfolio, entry, quotes.bar(entry.symbol, day), day)

    for position in list(portfolio.positions.values()):
        bar = quotes.bar(position.symbol, day)
        if position.symbol in pending_at_open:
            if bar:
                position.last_price = bar.close
        elif session_number == TARGET_SESSIONS:
            position.pending_exit = "第 20 个交易日到期清仓"
            fill_exit(portfolio, position, bar, day, at_close=True)
            if position.symbol in portfolio.positions and bar:
                position.last_price = bar.close
        else:
            mark_and_signal(portfolio, quotes, position, bar, day)

    if session_number < TARGET_SESSIONS:
        return "active"
    return "liquidating" if portfolio.positions else "completed"
