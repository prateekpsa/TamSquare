"""Combine method results: weights, central value, divergence (architecture.md §4.7).

weight = tier weight × freshness weight. Tier D inputs can never move the central value:
a method whose evidence includes a tier D fact gets weight 0 (it is still shown).
Methods more than 2× apart flag the estimate and name the input that drives the gap.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.conf import settings

from apps.calc.engine import NodeResult
from apps.calc.ranges import Range
from core.decimal_utils import CONTEXT, quantize

DEFAULTS = {
    "tier_weights": {"A": "1.0", "B": "0.8", "C": "0.5", "D": "0"},
    # (max data age in years, weight); older than the last bound gets the final weight.
    "freshness": [(1, "1.0"), (3, "0.8"), (5, "0.5")],
    "freshness_floor": "0.3",
    "divergence_ratio": "2",
}


def _config() -> dict[str, object]:
    return {**DEFAULTS, **getattr(settings, "CALC_TRIANGULATION", {})}


class InsufficientEvidence(ValueError):
    """No method has evidence strong enough to set a central value (all tier D)."""


@dataclass(frozen=True)
class MethodOutcome:
    method: str
    node: NodeResult


@dataclass(frozen=True)
class WeightedMethod:
    method: str
    range: Range
    weight: Decimal  # normalised 0–1 across methods
    raw_weight: Decimal
    tier: str | None
    age_years: int | None


@dataclass(frozen=True)
class Triangulation:
    range: Range
    methods: tuple[WeightedMethod, ...]
    divergence_flag: bool
    divergence_driver: str | None
    spread_ratio: Decimal


def tier_weight(tier: str | None) -> Decimal:
    weights: dict[str, str] = _config()["tier_weights"]  # type: ignore[assignment]
    # Methods built only from assumptions have no fact tier: weigh them like tier C.
    return Decimal(weights.get(tier or "C", "0"))


def freshness_weight(period_end: date | None, target_year: int) -> tuple[Decimal, int | None]:
    if period_end is None:
        return Decimal(_config()["freshness_floor"]), None  # type: ignore[arg-type]
    age = max(0, target_year - period_end.year)
    for max_age, weight in _config()["freshness"]:  # type: ignore[attr-defined]
        if age <= max_age:
            return Decimal(weight), age
    return Decimal(_config()["freshness_floor"]), age  # type: ignore[arg-type]


def _driver(outlier: MethodOutcome) -> str:
    """Name the input of the outlying method with the widest range (largest uncertainty)."""
    best = max(
        outlier.node.inputs,
        key=lambda item: (item[1].range.spread_ratio(), item[1].kind == "assumption"),
    )
    role, value = best
    return f"{value.label} ({role}) in the {outlier.method.replace('_', '-')} method"[:300]


def triangulate(outcomes: list[MethodOutcome], target_year: int) -> Triangulation:
    if not outcomes:
        raise InsufficientEvidence("no method produced a result")
    weighted: list[WeightedMethod] = []
    for o in outcomes:
        tw = tier_weight(o.node.worst_tier)
        fw, age = freshness_weight(o.node.oldest_period_end, target_year)
        weighted.append(
            WeightedMethod(o.method, o.node.range, Decimal(0), tw * fw, o.node.worst_tier, age)
        )
    total_weight = sum((w.raw_weight for w in weighted), Decimal(0))
    if total_weight <= 0:
        raise InsufficientEvidence("every method relies on tier D evidence")
    weighted = [
        WeightedMethod(
            w.method,
            w.range,
            quantize(CONTEXT.divide(w.raw_weight, total_weight)),
            w.raw_weight,
            w.tier,
            w.age_years,
        )
        for w in weighted
    ]

    def wavg(attr: str) -> Decimal:
        return CONTEXT.divide(
            sum((getattr(w.range, attr) * w.raw_weight for w in weighted), Decimal(0)),
            total_weight,
        )

    combined = Range(wavg("low"), wavg("base"), wavg("high")).quantized()
    bases = [o.node.range.base for o in outcomes if o.node.range.base > 0]
    spread = CONTEXT.divide(max(bases), min(bases)) if len(bases) >= 2 else Decimal(1)
    flag = spread > Decimal(str(_config()["divergence_ratio"]))
    driver = None
    if flag:
        central = combined.base
        outlier = max(
            outcomes,
            key=lambda o: (
                abs(CONTEXT.ln(CONTEXT.divide(o.node.range.base, central)))
                if o.node.range.base > 0 and central > 0
                else Decimal(0)
            ),
        )
        driver = _driver(outlier)
    return Triangulation(combined, tuple(weighted), flag, driver, quantize(spread))
