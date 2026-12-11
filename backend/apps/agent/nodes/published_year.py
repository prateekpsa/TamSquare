"""Which published figure to use for the target year, and how to bring it there.

A market report states its size for one year, often a forecast far past the estimate's target
year (a 2030 figure for a 2026 estimate). Used as is, it overstates the target-year market. Rules:

- a figure for the target year is used as is;
- a figure for another year is brought to the target year with the same report's stated growth
  rate (CAGR): figure × (1 + CAGR)^(target year − figure year), a traced growth_adjust.v1 node
  in the calculation (calc/formulas/growth.py), never a hidden adjustment;
- without a stated growth rate, a figure within one year of the target is used as is (the year
  mismatch is flagged in the note and the assumption's purpose); any other year is not used as
  a central value: in particular a future year more than one year beyond the target is never
  used raw. Such figures stay in the ledger as evidence;
- tier D evidence never sets the central value, so a growth rate that is tier D makes the
  adjusted figure tier D as well (the calculation takes the worst tier of its inputs).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from apps.evidence.published import scope_match
from apps.ledger.models import Fact

TIER_RANK = {"A": 0, "B": 1, "C": 2, "D": 3}
MAX_RAW_YEAR_GAP = 1  # years a figure may differ from the target year when used as is
MAX_ADJUST_YEARS = 15  # beyond this a constant growth rate is not credible
_GROWTH_LABEL = re.compile(r"\b(cagr|growth|compound)\b", re.IGNORECASE)


@dataclass(frozen=True)
class YearChoice:
    fact: Fact
    growth: Fact | None  # the report's growth rate when the figure is moved to the target year
    years: int  # target year − figure year (the exponent of the adjustment)
    gap: int  # figure year − target year

    @property
    def adjusted(self) -> bool:
        return self.growth is not None

    @property
    def tier(self) -> str:
        """Worst tier of what the used figure rests on."""
        tiers = [self.fact.tier] + ([self.growth.tier] if self.growth else [])
        return max(tiers, key=lambda t: TIER_RANK.get(t, 9))

    @property
    def note(self) -> str:
        year = self.fact.period_end.year
        if self.growth is not None:
            return (
                f"figure for {year} brought to the target year with the report's stated growth "
                f"rate ({self.growth.value.normalize():f}%, {self.growth.period_label})"
            )
        if self.gap:
            return (
                f"year mismatch: the figure is for {year}, the target year differs by {self.gap:+d}"
            )
        return ""


def is_growth_fact(fact: Fact) -> bool:
    return fact.unit == "percent" and bool(_GROWTH_LABEL.search(fact.label))


def _growth_for(fact: Fact, candidates: list[Fact], target_year: int) -> Fact | None:
    """The growth rate stated in the same report for this figure's market; the best-tiered one
    whose period spans both years first."""
    same_page = [
        g
        for g in candidates
        if g.series_id == fact.series_id
        and g.geography == fact.geography
        and g.value > 0
        and g.pk != fact.pk
    ]
    related = [g for g in same_page if scope_match(g.label, fact.label) != "none"]
    if not related and len(same_page) == 1:
        related = same_page  # the report's only growth rate
    if not related:
        return None
    year = fact.period_end.year
    low, high = sorted((year, target_year))

    def key(g: Fact) -> tuple[int, int, int, str]:
        spans = g.period_start.year <= low and g.period_end.year >= high
        return (TIER_RANK.get(g.tier, 9), 0 if spans else 1, -g.period_end.toordinal(), str(g.pk))

    return min(related, key=key)


def choose(
    figures: list[Fact], growth_facts: list[Fact], target_year: int
) -> tuple[list[YearChoice], list[str]]:
    """(usable choices, best first; reasons the other figures are not used)."""
    usable: list[YearChoice] = []
    reasons: list[str] = []
    for fact in figures:
        year = fact.period_end.year
        gap = year - target_year
        years = target_year - year
        if gap == 0:
            usable.append(YearChoice(fact, None, 0, 0))
            continue
        growth = _growth_for(fact, growth_facts, target_year)
        if growth is not None and abs(years) <= MAX_ADJUST_YEARS:
            usable.append(YearChoice(fact, growth, years, gap))
        elif abs(gap) <= MAX_RAW_YEAR_GAP:
            usable.append(YearChoice(fact, None, years, gap))
        else:
            reasons.append(
                f"{fact.label[:80]} is for {year}, not {target_year}, and the report states no "
                "growth rate to bring it to the target year"
            )
    usable.sort(key=lambda c: (TIER_RANK.get(c.tier, 9), abs(c.gap), c.adjusted, str(c.fact.pk)))
    return usable, reasons
