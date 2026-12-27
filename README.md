# PACT · Shift income reports

**Revenue fell 20%. Retained income rose 25%. Can both be right?**

Yes. When the mix of shifts changes, the share retained can move in the opposite direction to gross revenue. This standalone Python example compares confirmed payouts across two adjacent periods. A companion experiment checks a different risk — a draft with the right total and the wrong amounts for each source.

[Two-page engineering walkthrough](engineering.pdf) · [One-minute demo (MP4)](demo.mp4) · [Reporting code](income.py) · [Extraction checks](evaluation.py)

| Three-day window | Gross revenue | Retained income |
| --- | ---: | ---: |
| Previous | $250.00 | $40.00 |
| Current | $200.00 | $50.00 |
| Change | −20% | +25% |

The [first test](test_income.py) spans February 29. The middle day has no confirmed earnings, so the running balance stays flat. A pending shift stays visible as a count.

## Reproduce the checks

Python 3.11 or newer, standard library only. Run from the repository root.

```sh
python3 -m unittest -v
python3 evaluation.py
python3 benchmark.py
```

The suite has 17 tests across [reporting](test_income.py) and [extraction](test_evaluation.py). It runs without network access, credentials or customer data.

## What changed in reporting

The first release scanned all shifts for each chart bucket. A 365-day report has 53 weekly buckets. The new implementation assigns a shift to its day and bucket in the same pass, then sorts the resulting groups. Two shifts can tie on revenue. In that case the newest day wins, followed by the smallest model identifier. The winner stays the same across all six permutations in the tie regression test.

The input contract is one currency and one row per confirmed shift. Callers handle deduplication. The report rejects out-of-window shifts, mixed currencies, invalid durations and site amounts that disagree with gross revenue. A missing comparison period and a period with zero revenue have different meanings.

### Local benchmark

| Implementation | Median time |
| --- | ---: |
| Original public release | 851.7 ms |
| Single pass over shifts | 248.1 ms |

The reports matched field for field on this dataset. This **3.43× speedup** is one local measurement on ARM64 with CPython 3.12.16, five timed runs after one warm-up per version. The [benchmark](benchmark.py) generates 100,000 synthetic shifts over 365 days for 97 identifiers with unique gross amounts. It excludes input creation, storage and network time. Results depend on the machine and data distribution.

To compare against the original code, run these commands in a full clone with the original commit available. Use an empty temporary directory for the baseline.

```sh
tmpdir=$(mktemp -d)
git show 8c81d3a:income.py > "$tmpdir/baseline.py"
PYTHONPATH="$tmpdir" python3 -B benchmark.py --compare
```

## When the right total hides a wrong draft

North earned $120.01 and South earned $79.99. Swap the labels and the total is still $200.00. Both amounts still occur in the text.

[The replay](evaluation.py) uses 25 examples each of correct drafts, swapped amounts, one-cent errors and duplicate sources. Both verifiers require valid rows, matching labels and a matching total. Only the second compares each amount with its specific source.

| Rule | Correct drafts accepted | Incorrect drafts accepted |
| --- | ---: | ---: |
| Compare the collection of amounts | 25 / 25 | 25 / 75 |
| Compare each source and amount | 25 / 25 | 0 / 75 |

The test deliberately uses a narrow statement format and simulated candidates. The counts measure the rules on those examples. No model was called. A real accuracy study would need independent labels, unseen formats and a representative sample.

## Scope

This repository started with an extract from PACT Software. The reporting changes and offline replay are public demonstrations. [records.py](records.py) supplies minimal data types. The production ledger, payout rules, live model integrations and customer records stay outside this repository.
