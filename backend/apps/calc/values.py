"""Inputs to the calculator: each is a fact, an assumption or an earlier calc node."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from apps.calc.ranges import Range

Kind = Literal["fact", "assumption", "node"]


@dataclass(frozen=True)
class CalcValue:
    kind: Kind
    ref: str  # fact/assumption UUID, or node key
    label: str
    range: Range
    unit: str  # FactUnit value
    currency: str | None = None
    tier: str | None = None  # facts: A–D
    period_end: date | None = None  # facts: end of the data period
    version: int | None = None  # assumptions: version used
    # Worst fact tier and oldest period among everything that fed a node (for grading).
    worst_tier: str | None = None
    oldest_period_end: date | None = None

    @property
    def effective_tier(self) -> str | None:
        return self.tier if self.kind == "fact" else self.worst_tier

    @property
    def effective_period_end(self) -> date | None:
        return self.period_end if self.kind == "fact" else self.oldest_period_end
