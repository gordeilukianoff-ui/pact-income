"""Offline replay of extraction errors on a narrow, synthetic statement format.

The verifier sees a source document and a proposed extraction. Only the scorer
sees the labels. No provider, network access or model inference is involved.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Iterator

Proposal = dict[str, int]
Verifier = Callable[[str, Proposal], bool]
ROW = re.compile(r"([A-Z][a-z]+) +([0-9]{1,9})\.([0-9]{2})")


def entries(text: str) -> list[tuple[str, int]] | None:
    rows = []
    for line in text.splitlines():
        match = ROW.fullmatch(line)
        if not match:
            return None
        label, whole, fraction = match.groups()
        rows.append((label, int(whole) * 100 + int(fraction)))
    return rows


def verify(text: str, candidate: Proposal, *, bind_labels: bool = True) -> bool:
    """Return True for a consistent draft. False routes the full document to review."""
    if not candidate or any(type(v) is not int or v < 0 for v in candidate.values()):
        return False
    rows = entries(text)
    if not rows or len(rows) != len(dict(rows)):
        return False
    values = dict(rows)
    total = values.pop("Total", None)
    if values.keys() != candidate.keys() or total != sum(candidate.values()):
        return False
    if bind_labels:
        return candidate == values
    return sorted(values.values()) == sorted(candidate.values())


@dataclass(frozen=True)
class Case:
    kind: str
    text: str
    candidate: Proposal
    expected: Proposal | None  # None means an ambiguous document


def cases() -> Iterator[Case]:
    def fmt(n: int) -> str:
        return f"{n // 100}.{n % 100:02d}"

    for i in range(1, 26):
        x, y = 12000 + i, 8000 - i
        text = f"North {fmt(x)}\nSouth {fmt(y)}\nTotal {fmt(x + y)}"
        gold = {"North": x, "South": y}
        yield Case("correct", text, gold.copy(), gold)
        yield Case("swapped", text, {"North": y, "South": x}, gold)
        yield Case("one cent high", text, {**gold, "North": x + 1}, gold)
        yield Case("duplicate source", f"North 0.01\n{text}", gold.copy(), None)


@dataclass
class Score:
    correct: int = 0
    accepted_correct: int = 0
    incorrect: int = 0
    accepted_incorrect: int = 0


def evaluate(verifier: Verifier) -> Score:
    s = Score()
    for case in cases():
        accepted = verifier(case.text, case.candidate)
        if case.candidate == case.expected:
            s.correct += 1
            s.accepted_correct += int(accepted)
        else:
            s.incorrect += 1
            s.accepted_incorrect += int(accepted)
    return s


if __name__ == "__main__":
    for name, bind in [("amounts only", False), ("source + amount", True)]:
        score = evaluate(lambda doc, draft: verify(doc, draft, bind_labels=bind))
        print(f"{name:16} correct accepted {score.accepted_correct}/{score.correct}   "
              f"incorrect accepted {score.accepted_incorrect}/{score.incorrect}")
