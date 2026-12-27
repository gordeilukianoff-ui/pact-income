"""Compare confirmed shift income over two adjacent calendar windows."""

from __future__ import annotations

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


def _running(cur: Currency, first: date, n: int, xs: Sequence[Counted], of: str) -> tuple[Money, ...]:
    per_day = [0] * n
    for c in xs:
        i = (c.day - first).days
        if 0 <= i < n:
            per_day[i] += (owners_of(c.payout) if of == "owners" else c.payout.revenue).amount
    out, acc = [], 0
    for v in per_day:
        acc += v
        out.append(Money(acc, cur))
    return tuple(out)


def _sum(cur: Currency, ms: Sequence[Money]) -> Money:
    return Money(sum(m.amount for m in ms), cur)


def report(
    cur: Currency,
    today: date,
    days: int | None,
    earliest: date | None,
    now: Sequence[Counted],
    waiting: int,
    before: Sequence[Counted] | None,
) -> Income:
    """Aggregate the counted shifts of the window (``now``) and of the window before it (``before``; None for all
    time) into the screen's figures."""
    first, last, n = window(today, days, earliest)
    step = 7 if n >= WEEKLY_FROM else 1
    buckets: list[Bucket] = []
    d = first
    while d <= last:
        e = min(d + timedelta(days=step - 1), last)
        inside = [c for c in now if d <= c.day <= e]
        per_model: dict[str, int] = {}
        for c in inside:
            per_model[c.model] = per_model.get(c.model, 0) + owners_of(c.payout).amount
        buckets.append(
            Bucket(
                d,
                e,
                _sum(cur, [owners_of(c.payout) for c in inside]),
                _sum(cur, [c.payout.revenue for c in inside]),
                tuple((m, Money(v, cur)) for m, v in sorted(per_model.items())),
            )
        )
        d = e + timedelta(days=1)

    def holders_of(xs: Sequence[Counted]) -> dict[tuple[str, str], int]:
        out: dict[tuple[str, str], int] = {}
        for c in xs:
            for who, role, m in owners_lines(c.payout):
                out[(who, role)] = out.get((who, role), 0) + m.amount
        return out

    h_now = holders_of(now)
    h_prev = holders_of(before) if before is not None else None
    keys = sorted(set(h_now) | set(h_prev or {}), key=lambda k: (k[1] != "studio", k[1], k[0]))
    holders = []
    for who, role in keys:
        amount = Money(h_now.get((who, role), 0), cur)
        prev = Money(h_prev.get((who, role), 0), cur) if h_prev is not None else None
        holders.append(Holder(who, role, amount, prev, change(amount, prev)))

    by_model: dict[str, list[Counted]] = {}
    for c in now:
        by_model.setdefault(c.model, []).append(c)
    models = []
    for m, xs in sorted(by_model.items()):
        sites: dict[str, int] = {}
        for c in xs:
            for site, amount in c.sites:
                sites[site] = sites.get(site, 0) + amount.amount
        models.append(
            ModelIncome(
                m,
                _sum(cur, [owners_of(c.payout) for c in xs]),
                _sum(cur, [c.payout.revenue for c in xs]),
                len(xs),
                tuple((s, Money(v, cur)) for s, v in sorted(sites.items(), key=lambda kv: (-kv[1], kv[0]))),
            )
        )
    models.sort(key=lambda x: (-x.revenue.amount, x.model))

    best = max(now, key=lambda c: (c.payout.revenue.amount, c.day), default=None)
    owners = _sum(cur, [owners_of(c.payout) for c in now])
    pace = (Decimal(owners.amount) * 365 / n).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    prev_first = first - timedelta(days=n)
    prev_owners = _sum(cur, [owners_of(c.payout) for c in before]) if before is not None else None
    return Income(
        first=first,
        last=last,
        days=n,
        all_time=days is None,
        owners=owners,
        revenue=_sum(cur, [c.payout.revenue for c in now]),
        prev_owners=prev_owners,
        prev_revenue=_sum(cur, [c.payout.revenue for c in before]) if before is not None else None,
        buckets=tuple(buckets),
        running=_running(cur, first, n, now, "owners"),
        prev_running=_running(cur, prev_first, n, before, "owners") if before is not None else None,
        running_revenue=_running(cur, first, n, now, "revenue"),
        prev_running_revenue=_running(cur, prev_first, n, before, "revenue") if before is not None else None,
        holders=tuple(holders),
        models=tuple(models),
        shifts=len(now),
        waiting=waiting,
        record=Record(best.day, best.model, best.payout.revenue) if best else None,
        pace_year=Money(int(pace), cur),
        change_pct=change(owners, prev_owners),
        gap=Money(abs(owners.amount - prev_owners.amount), cur) if prev_owners is not None else None,
        ahead=prev_owners is None or owners.amount >= prev_owners.amount,
    )
