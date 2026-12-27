"""Compare confirmed shift income over two adjacent calendar windows."""

from __future__ import annotations

from collections import defaultdict
from itertools import accumulate
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from records import Currency, Money, Role, ShiftPayout

RANGES = (7, 30, 90)  # days; None = all time
WEEKLY_FROM = 93  # a window longer than this is drawn by weeks
STUDIO = "studio"  # holder of the studio share and the unallocated rest


@dataclass(frozen=True, slots=True)
class Counted:
    """One shift whose sites all have accepted amounts, with its split."""

    day: date
    model: str
    sites: tuple[tuple[str, Money], ...]
    payout: ShiftPayout


@dataclass(frozen=True, slots=True)
class Bucket:
    first: date
    last: date
    owners: Money
    revenue: Money
    by_model: tuple[tuple[str, Money], ...]


@dataclass(frozen=True, slots=True)
class Holder:
    who: str  # a person, or STUDIO
    role: str  # "studio", "owner" or "partner"
    amount: Money
    prev: Money | None
    change_pct: int | None


@dataclass(frozen=True, slots=True)
class ModelIncome:
    model: str
    owners: Money
    revenue: Money
    shifts: int
    sites: tuple[tuple[str, Money], ...]  # revenue by site, largest first


@dataclass(frozen=True, slots=True)
class Record:
    day: date
    model: str
    revenue: Money


@dataclass(frozen=True, slots=True)
class Income:
    first: date
    last: date
    days: int
    all_time: bool
    owners: Money
    revenue: Money
    prev_owners: Money | None  # None for "all time"
    prev_revenue: Money | None
    buckets: tuple[Bucket, ...]
    running: tuple[Money, ...]  # owners' part summed day by day, one per day of the window
    prev_running: tuple[Money, ...] | None
    running_revenue: tuple[Money, ...]
    prev_running_revenue: tuple[Money, ...] | None
    holders: tuple[Holder, ...]
    models: tuple[ModelIncome, ...]
    shifts: int
    waiting: int
    record: Record | None
    pace_year: Money  # owners' part at this window's daily pace over 365 days, rounded half up
    change_pct: int | None  # owners' part against the window before, whole percent; None without a base
    gap: Money | None  # how far the owners' part is from the window before (never negative); None for all time
    ahead: bool  # True when this window is at or above the window before


def change(now: Money, prev: Money | None) -> int | None:
    """Whole percent of change, half up; None when there is nothing to compare with."""
    if prev is None or prev.amount <= 0:
        return None
    return int((Decimal(now.amount) * 100 / prev.amount - 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def owners_lines(po: ShiftPayout) -> list[tuple[str, str, Money]]:
    """Who of the owners' side gets what from one shift: the studio (share after commissions + unallocated rest)
    and each named owner and partner."""
    out = [(STUDIO, "studio", po.studio_after_commissions + po.unallocated)]
    for x in po.lines:
        if x.role is Role.OWNER or x.role is Role.PARTNER:
            out.append((x.who, x.role.value, x.amount))
    return out


def owners_of(po: ShiftPayout) -> Money:
    total = Money.zero(po.revenue.currency)
    for _, _, m in owners_lines(po):
        total += m
    return total


def window(today: date, days: int | None, earliest: date | None) -> tuple[date, date, int]:
    """First and last day of the window and its length; "all time" starts at the first shift (or today)."""
    if days is None:
        first = min(earliest, today) if earliest else today
        return first, today, (today - first).days + 1
    return today - timedelta(days=days - 1), today, days


class _Period:
    """Index each confirmed shift once. Store totals, never the source rows."""

    def __init__(self, cur: Currency, first: date, days: int, rows: Sequence[Counted], *, detail: bool):
        self.retained = [0] * days
        self.gross = [0] * days
        self.holders: dict[tuple[str, str], int] = defaultdict(int)
        self.step = 7 if days >= WEEKLY_FROM else 1
        self.chart: list[dict[str, int]] = [defaultdict(int) for _ in range(0, days, self.step)]
        self.sites: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        self.owners: dict[str, int] = defaultdict(int)
        self.counts: dict[str, int] = defaultdict(int)
        self.best: Record | None = None
        self.cur = cur
        self.first = first
        for c in rows:
            day = (c.day - first).days
            if not 0 <= day < days:
                raise ValueError("shift outside reporting window")
            p = c.payout
            amounts = (p.revenue, p.unallocated, p.studio_after_commissions,
                       *(line.amount for line in p.lines), *(v for _, v in c.sites))
            if any(m.currency != cur for m in amounts):
                raise ValueError("currency mismatch")
            if sum(v.amount for _, v in c.sites) != p.revenue.amount:
                raise ValueError("site amounts do not reconcile to shift revenue")

            retained = 0
            for who, role, money in owners_lines(p):
                retained += money.amount
                self.holders[who, role] += money.amount
            self.retained[day] += retained
            self.gross[day] += p.revenue.amount
            if not detail:
                continue
            self.chart[day // self.step][c.model] += retained
            self.owners[c.model] += retained
            self.counts[c.model] += 1
            for site, value in c.sites:
                self.sites[c.model][site] += value.amount
            # Highest revenue, then most recent day, then smallest stable identifier.
            b = self.best
            if b is None or self._rank(p.revenue, c.day, c.model) < self._rank(b.revenue, b.day, b.model):
                self.best = Record(c.day, c.model, p.revenue)

    @staticmethod
    def _rank(value: Money, day: date, model: str) -> tuple[int, int, str]:
        return -value.amount, -day.toordinal(), model

    def running(self, values: list[int]) -> tuple[Money, ...]:
        return tuple(Money(x, self.cur) for x in accumulate(values))

    def buckets(self) -> tuple[Bucket, ...]:
        result = []
        for i, breakdown in enumerate(self.chart):
            a = i * self.step
            z = min(a + self.step, len(self.gross))
            result.append(Bucket(
                self.first + timedelta(days=a), self.first + timedelta(days=z - 1),
                Money(sum(self.retained[a:z]), self.cur), Money(sum(self.gross[a:z]), self.cur),
                tuple((m, Money(v, self.cur)) for m, v in sorted(breakdown.items())),
            ))
        return tuple(result)

    def models(self) -> tuple[ModelIncome, ...]:
        result = []
        for m, count in self.counts.items():
            sites = sorted(self.sites[m].items(), key=lambda pair: (-pair[1], pair[0]))
            result.append(ModelIncome(
                m, Money(self.owners[m], self.cur), Money(sum(self.sites[m].values()), self.cur),
                count, tuple((site, Money(v, self.cur)) for site, v in sites),
            ))
        return tuple(sorted(result, key=lambda x: (-x.revenue.amount, x.model)))


def report(
    cur: Currency,
    today: date,
    days: int | None,
    earliest: date | None,
    now: Sequence[Counted],
    waiting: int,
    before: Sequence[Counted] | None,
) -> Income:
    """Compare adjacent windows. None means no baseline, an empty list means zero activity."""
    if days is not None and (type(days) is not int or days <= 0):
        raise ValueError("days must be a positive integer")
    if type(waiting) is not int or waiting < 0:
        raise ValueError("waiting must be a nonnegative integer")
    if days is None and before is not None:
        raise ValueError("all-time reports have no previous period")
    first, last, n = window(today, days, earliest)
    current = _Period(cur, first, n, now, detail=True)
    prev = None
    if before is not None:
        prev = _Period(cur, first - timedelta(days=n), n, before, detail=False)

    keys = set(current.holders)
    if prev:
        keys.update(prev.holders)
    holders = []
    for who, role in sorted(keys, key=lambda k: (k[1] != STUDIO, k[1], k[0])):
        value = Money(current.holders.get((who, role), 0), cur)
        baseline = Money(prev.holders.get((who, role), 0), cur) if prev else None
        holders.append(Holder(who, role, value, baseline, change(value, baseline)))

    owners = Money(sum(current.retained), cur)
    previous = Money(sum(prev.retained), cur) if prev else None
    pace = (Decimal(owners.amount) * 365 / n).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return Income(
        first=first, last=last, days=n, all_time=days is None,
        owners=owners, revenue=Money(sum(current.gross), cur),
        prev_owners=previous, prev_revenue=Money(sum(prev.gross), cur) if prev else None,
        buckets=current.buckets(), running=current.running(current.retained),
        prev_running=prev.running(prev.retained) if prev else None,
        running_revenue=current.running(current.gross),
        prev_running_revenue=prev.running(prev.gross) if prev else None,
        holders=tuple(holders), models=current.models(), shifts=len(now), waiting=waiting,
        record=current.best, pace_year=Money(int(pace), cur),
        change_pct=change(owners, previous),
        gap=Money(abs(owners.amount - previous.amount), cur) if previous else None,
        ahead=previous is None or owners.amount >= previous.amount,
    )
