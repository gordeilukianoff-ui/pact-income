"""Minimal input types for the standalone example. All amounts are in minor units."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Currency(StrEnum):
    USD = "USD"
    EUR = "EUR"


@dataclass(frozen=True, slots=True)
class Money:
    amount: int
    currency: Currency

    def __post_init__(self) -> None:
        if type(self.amount) is not int:
            raise TypeError("expected integer minor units")

    @classmethod
    def zero(cls, currency: Currency) -> Money:
        return cls(0, currency)

    def __add__(self, other: Money) -> Money:
        if self.currency != other.currency:
            raise ValueError("currency mismatch")
        return Money(self.amount + other.amount, self.currency)


class Role(StrEnum):
    OWNER = "owner"
    PARTNER = "partner"
    STAFF = "staff"


@dataclass(frozen=True, slots=True)
class Line:
    who: str
    role: Role
    amount: Money


@dataclass(frozen=True, slots=True)
class ShiftPayout:
    revenue: Money
    studio_after_commissions: Money
    unallocated: Money
    lines: tuple[Line, ...] = ()
