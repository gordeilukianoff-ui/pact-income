from dataclasses import replace
from datetime import date, timedelta
from itertools import permutations
import unittest

from income import Counted, change, report
from records import Currency, Line, Money, Role, ShiftPayout

USD = Currency.USD
END = date(2024, 3, 1)


def cents(n: int) -> Money:
    return Money(n, USD)


def shift(days_ago, model, gross, retained, *lines):
    day = END - timedelta(days=days_ago)
    payout = ShiftPayout(cents(gross), cents(retained), cents(0), lines)
    return Counted(day, model, (("North", cents(gross)),), payout)


class IncomeTests(unittest.TestCase):
    def test_leap_day_and_an_unconfirmed_shift(self):
        now = [shift(2, "A", 8000, 2000), shift(0, "B", 12000, 3000)]
        before = [shift(5, "B", 25000, 4000)]
        r = report(USD, END, 3, None, now, 1, before)
        self.assertEqual((r.shifts, r.waiting), (2, 1))
        self.assertEqual(r.buckets[1].first, date(2024, 2, 29))
        self.assertEqual(r.running, (cents(2000), cents(2000), cents(5000)))
        self.assertEqual(r.prev_running, (cents(4000),) * 3)
        self.assertLess(r.revenue.amount, r.prev_revenue.amount)
        self.assertEqual((r.change_pct, r.gap, r.ahead), (25, cents(1000), True))

    def test_staff_pay_and_departed_partner(self):
        old = shift(7, "A", 1000, 100, Line("P", Role.PARTNER, cents(50)))
        new = shift(0, "A", 1000, 100, Line("Q", Role.OWNER, cents(50)),
                    Line("Q", Role.STAFF, cents(850)))
        r = report(USD, END, 7, None, [new], 0, [old])
        self.assertEqual(r.owners, cents(150))
        self.assertEqual([(h.who, h.role, h.change_pct) for h in r.holders], [
            ("studio", "studio", 0), ("Q", "owner", None), ("P", "partner", -100)
        ])

    def test_all_time_includes_the_partial_last_week(self):
        first = END - timedelta(days=92)
        r = report(USD, END, None, first, [shift(92, "A", 100, 25), shift(0, "B", 8, 2)], 0, None)
        self.assertEqual(len(r.buckets), 14)
        self.assertEqual(r.buckets[-1].first, END - timedelta(days=1))
        self.assertEqual(r.buckets[-1].last, END)
        self.assertEqual(r.running[-1], cents(27))
        self.assertIsNone(r.prev_running)
        self.assertIsNone(r.gap)

    def test_empty_history(self):
        r = report(USD, END, None, None, [], 0, None)
        self.assertEqual((r.days, r.record, r.owners), (1, None, cents(0)))
        self.assertIsNone(r.change_pct)

    def test_half_percent_ties_round_away_from_zero(self):
        self.assertEqual(change(cents(201), cents(200)), 1)
        self.assertEqual(change(cents(199), cents(200)), -1)
        self.assertIsNone(change(cents(1), cents(0)))

    def test_totals_reconcile_for_every_input_order(self):
        rows = [shift(6, "A", 1001, 101), shift(0, "B", 799, 99),
                shift(1, "A", 199, 23), shift(0, "A", 10, 1)]
        reference = report(USD, END, 7, None, rows, 0, [])
        for order in permutations(rows):
            r = report(USD, END, 7, None, order, 0, [])
            self.assertEqual(r, reference)
            self.assertEqual(r.running_revenue[-1], cents(2009))
            self.assertEqual(r.running[-1], cents(224))
            self.assertEqual(sum(b.owners.amount for b in r.buckets), 224)
            self.assertEqual(sum(h.amount.amount for h in r.holders), 224)
            self.assertEqual(sum(m.owners.amount for m in r.models), 224)

    def test_tied_records_have_a_stable_winner(self):
        rows = [shift(0, "B", 100, 30), shift(0, "A", 100, 10), shift(1, "C", 100, 20)]
        for order in permutations(rows):
            r = report(USD, END, 7, None, order, 0, [])
            self.assertEqual((r.record.day, r.record.model), (END, "A"))

    def test_wrong_window_fails_before_aggregation(self):
        for current, previous in [([shift(7, "A", 50, 1)], []),
                                  ([], [shift(6, "B", 70, 2)]),
                                  ([shift(-1, "B", 70, 2)], [])]:
            with self.assertRaises(ValueError):
                report(USD, END, 7, None, current, 0, previous)

    def test_invalid_inputs(self):
        for days in [0, -1, True]:
            with self.assertRaises(ValueError):
                report(USD, END, days, None, [], 0, [])
        with self.assertRaises(ValueError):
            report(USD, END, 7, None, [], -1, [])
        with self.assertRaises(ValueError):
            report(USD, END, None, None, [], 0, [])

    def test_currency_checked_on_every_component(self):
        row = shift(0, "A", 50, 10)
        p = row.payout
        eur = Money(50, Currency.EUR)
        for wrong in [replace(row, sites=(("North", eur),)),
                      replace(row, payout=replace(p, revenue=eur)),
                      replace(row, payout=replace(p, studio_after_commissions=eur)),
                      replace(row, payout=replace(p, unallocated=eur)),
                      replace(row, payout=replace(p, lines=(Line("Z", Role.STAFF, eur),)))]:
            with self.assertRaisesRegex(ValueError, "currency"):
                report(USD, END, 7, None, [wrong], 0, [])

    def test_site_amounts_must_reconcile(self):
        row = replace(shift(0, "A", 50, 10), sites=(("North", cents(49)),))
        with self.assertRaisesRegex(ValueError, "revenue"):
            report(USD, END, 7, None, [row], 0, [])

    def test_week_boundary_and_inclusive_end(self):
        for n in (92, 93, 365):
            rows = [shift(i, "X", i + 1, 1) for i in range(n)]
            r = report(USD, END, n, None, rows, 0, [])
            self.assertEqual(len(r.buckets), n if n == 92 else (n + 6) // 7)
            self.assertEqual(r.buckets[-1].last, END)
            self.assertEqual(r.running[-1], cents(n))
            for b in r.buckets:
                expected = sum(x.payout.revenue.amount for x in rows if b.first <= x.day <= b.last)
                self.assertEqual(b.revenue, cents(expected))


if __name__ == "__main__":
    unittest.main()
