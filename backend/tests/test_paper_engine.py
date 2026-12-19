from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import unittest

from app.paper_engine import (
    INITIAL_CASH,
    SYMBOLS,
    Entry,
    Portfolio,
    Position,
    Quotes,
    fees,
    prepare_entries,
    registration_dates,
    trade_session,
)


SYMBOL = SYMBOLS[0]
FIRST_DAY = date(2026, 12, 10)


def bar(day, open_price, close, *, volume=1000, flat=False):
    open_price, close = map(Decimal, (open_price, close))
    high = max(open_price, close) + (0 if flat else 1)
    low = min(open_price, close) - (0 if flat else 1)
    return day, open_price, high, low, close, volume


def quotes(**rows):
    dates = {row[0] for bars in rows.values() for row in bars}
    return Quotes(rows, dates)


class PaperEngineTest(unittest.TestCase):
    def test_registration_does_not_look_back_to_same_open_after_cutoff(self):
        now = datetime(2026, 12, 11, 1, 15, tzinfo=timezone.utc)
        today, cutoff, earliest = registration_dates(now)
        self.assertEqual((today, cutoff, earliest), (date(2026, 12, 11), FIRST_DAY, date(2026, 12, 12)))
        self.assertEqual(registration_dates(now - timedelta(minutes=1))[2], today)
        self.assertEqual(registration_dates(now + timedelta(hours=10))[1], today)

    def test_entry_uses_only_signal_day_history_and_respects_lot_and_ranking(self):
        days = [FIRST_DAY - timedelta(days=offset) for offset in reversed(range(21))]
        trend = [bar(day, 100 + index, 100 + index) for index, day in enumerate(days)]
        future_drop = bar(FIRST_DAY + timedelta(days=1), 50, 50)
        expensive = [bar(day, 1000 + index, 1000 + index) for index, day in enumerate(days)]
        history = quotes(**{SYMBOL: trend + [future_drop], SYMBOLS[1]: expensive})
        entries, events = prepare_entries(history, FIRST_DAY, entered=set(), slots=3)
        self.assertEqual(entries, [Entry(SYMBOL, 200)])
        self.assertTrue(any(event.symbol == SYMBOLS[1] and event.kind == "skip" and "100 股" in event.reason for event in events))
        self.assertEqual(prepare_entries(history, FIRST_DAY, entered={SYMBOL}, slots=3)[0], [])

    def test_stop_uses_next_open_and_realized_cash_includes_both_fees(self):
        next_day = FIRST_DAY + timedelta(days=1)
        history = quotes(**{SYMBOL: [bar(FIRST_DAY, 100, 94), bar(next_day, 90, 97)]})
        portfolio = Portfolio(INITIAL_CASH, {})
        self.assertEqual(trade_session(portfolio, [Entry(SYMBOL, 100)], history, FIRST_DAY, 1), "active")
        self.assertEqual(portfolio.cash, Decimal("89995.00"))
        self.assertIsNotNone(portfolio.positions[SYMBOL].pending_exit)
        trade_session(portfolio, [], history, next_day, 2)
        self.assertNotIn(SYMBOL, portfolio.positions)
        sale = next(event for event in portfolio.events if event.kind == "sell")
        self.assertEqual(sale.price, 90)
        self.assertEqual(sale.fees, Decimal("9.50"))
        self.assertEqual(sale.realized_pnl, Decimal("-1014.50"))
        self.assertEqual(portfolio.cash, INITIAL_CASH + sale.realized_pnl)

    def test_session_twenty_defers_flat_sale_then_liquidates_at_next_open(self):
        expiration = FIRST_DAY + timedelta(days=30)
        next_day = expiration + timedelta(days=1)
        history = quotes(**{SYMBOL: [bar(expiration, 105, 105, flat=True), bar(next_day, 108, 111)]})
        original_fees = fees(Decimal(10000))
        position = Position(SYMBOL, 100, Decimal(100), FIRST_DAY, original_fees, Decimal(104))
        portfolio = Portfolio(INITIAL_CASH - 10000 - original_fees, {SYMBOL: position})
        self.assertEqual(trade_session(portfolio, [], history, expiration, 20), "liquidating")
        self.assertEqual(position.last_price, 105)
        self.assertEqual(portfolio.events[-1].kind, "defer")
        self.assertEqual(trade_session(portfolio, [], history, next_day, 20), "completed")
        self.assertEqual(portfolio.events[-1].price, 108)
        self.assertEqual(portfolio.events[-1].realized_pnl, Decimal("784.60"))

    def test_open_gap_does_not_exceed_budget_and_flat_bar_does_not_fill(self):
        history = quotes(**{SYMBOL: [bar(FIRST_DAY, 310, 290)], SYMBOLS[1]: [bar(FIRST_DAY, 22, 22, flat=True)]})
        portfolio = Portfolio(INITIAL_CASH, {})
        trade_session(portfolio, [Entry(SYMBOL, 100), Entry(SYMBOLS[1], 100)], history, FIRST_DAY, 1)
        self.assertEqual(portfolio.cash, INITIAL_CASH)
        self.assertEqual(portfolio.positions, {})
        self.assertEqual([event.kind for event in portfolio.events], ["skip", "skip"])


if __name__ == "__main__":
    unittest.main()
