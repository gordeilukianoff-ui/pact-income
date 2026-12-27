# PACT · Shift income reports

**Revenue fell 20%. The owners’ share rose 25%. Can both be right?**

Yes. The mix of shifts changed. This Python module takes confirmed payouts and builds the figures behind an income dashboard. It tracks gross revenue and retained income separately, down to the last cent.

| Three-day window | Gross revenue | Owners’ share |
| --- | ---: | ---: |
| Previous | $250.00 | $40.00 |
| Current | $200.00 | $50.00 |
| Change | −20% | +25% |

The [first test](test_income.py) reproduces this example across February 29. The middle day has no confirmed income, so the running balance stays flat. One shift is still awaiting confirmation.

## Run it

Python 3.11 or newer, standard library only. Run from this directory.

```sh
python3 -m unittest -v
```

## Read the code

Start with [`report()` in income.py](income.py). It compares adjacent periods, groups income by person and role, and returns daily running totals alongside daily or weekly chart data.

- A partner who earned money only in the previous period still appears with a 100% decline. A new partner has no percentage baseline.
- A person can hold several roles. Staff pay stays separate from that person’s ownership income.
- At 93 days the chart switches to seven-day buckets. The last bucket can be shorter. Running totals keep daily resolution.

[The tests](test_income.py) also check half-percent rounding and reconcile the same four shifts in all 24 input orders.

## Scope

The reporting classes and functions come from an earlier version of PACT Software. [records.py](records.py) supplies standalone input types. The tests use synthetic shifts. Payout calculation, storage and customer data are outside this example.

The caller supplies a single currency, a positive window length or all-time mode, and rows already filtered into their respective windows. The report scans the current rows once per chart bucket. For long histories, grouping shifts in one pass would reduce that cost.
