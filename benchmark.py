"""Time only the report call on deterministic synthetic data. Optional baseline from the first release."""
import argparse
import gc
import statistics
from datetime import date, timedelta
from time import perf_counter

import income
from records import Currency, Money, ShiftPayout

END = date(2026, 1, 1)
USD = Currency.USD


def shifts(size, days):
    for i in range(size):
        gross = Money(1000 + i, USD)
        payout = ShiftPayout(gross, Money((i + 1000) // 5, USD), Money.zero(USD))
        yield income.Counted(END - timedelta(days=i % days), f"M{i % 97:02d}",
                             (("North", gross),), payout)


def measure(fn, rows, days, repeats):
    times = []
    result = fn(USD, END, days, None, rows, 0, [])
    for _ in range(repeats):
        gc.collect()
        t = perf_counter()
        result = fn(USD, END, days, None, rows, 0, [])
        times.append(perf_counter() - t)
    if result.revenue.amount != len(rows) * (1999 + len(rows)) // 2:
        raise AssertionError("gross total mismatch")
    return result, statistics.median(times)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=100_000)
    ap.add_argument("--days", type=int, default=365)
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--compare", action="store_true", help="import baseline.py from the first release")
    args = ap.parse_args()
    if min(args.rows, args.days, args.runs) <= 0:
        ap.error("rows, days and runs must be positive")
    rows = list(shifts(args.rows, args.days))
    result, seconds = measure(income.report, rows, args.days, args.runs)
    print(f"{len(rows):,} synthetic shifts / {args.days} days / {args.runs} runs")
    print(f"Median {seconds:.4f} s")
    if args.compare:
        import baseline
        old, earlier = measure(baseline.report, rows, args.days, args.runs)
        # The two modules define distinct dataclasses with the same fields.
        from dataclasses import asdict
        if asdict(result) != asdict(old):
            raise AssertionError("baseline differs")
        print(f"Baseline {earlier:.4f} s / {earlier / seconds:.2f}x speedup / equal reports")


if __name__ == "__main__":
    main()
