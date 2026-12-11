"""Combine method results: weights, central value, divergence (architecture.md §4.7).

weight = tier weight × freshness weight × (`unanchored_prior_weight`, default 0.5, when the
method rests on an unanchored prior: an agent-proposed assumption no independent fact supports).
Tier D inputs can never move the central value: a method whose evidence includes a tier D fact
gets weight 0 (it is still shown).
Methods more than 2× apart flag the estimate and name the input that drives the gap.

Robust central value: when the methods are more than `outlier_trigger_ratio` (10×) apart, a
plain weighted mean would be set by the most extreme value. The central value is then the
weighted mean of the methods within `outlier_band_ratio` (3×) of the weighted median of the
weighted methods; the others get weight 0 with a recorded note (still shown, still flagged).
The median uses only methods with a positive weight, so tier D still cannot set it. It needs
at least three weighted methods: with two, the "median" is just the heavier one, and the data
cannot say which is wrong (the heavier one may rest on a bad input), so the plain weighted
mean is kept and the estimate stays flagged. Likewise when no method is near the middle.
The weights are what the blend.v1 node records, so lineage recomputes it from its stored
inputs either way.

Every method without weight carries the reason in `WeightedMethod.exclusion` (tier D evidence,
or the outlier note), which the pipeline stores on the method run. When the methods that still
carry weight are more than 2× apart, a weighted mean would hide the disagreement (two or three
methods can be left after the filter): the range is then widened to span them all (blend.v2) and
`Triangulation.widened` is set. `spread_ratio` always covers every method that ran, so the grade
(calc/grading.py) sees disagreement with excluded methods too.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from django.conf import settings

from apps.calc.engine import NodeResult
from apps.calc.formulas.aggregate import BLEND_SPAN_RATIO, blend_range
from apps.calc.ranges import Range
from core.decimal_utils import CONTEXT, quantize

DEFAULTS = {
    "tier_weights": {"A": "1.0", "B": "0.8", "C": "0.5", "D": "0"},
    # (max data age in years, weight); older than the last bound gets the final weight.
    "freshness": [(1, "1.0"), (3, "0.8"), (5, "0.5")],
    "freshness_floor": "0.3",
    "divergence_ratio": "2",
    "outlier_exclusion": True,
    "outlier_trigger_ratio": "10",
    "outlier_band_ratio": "3",
    # Multiplies the weight of a method that rests on an unanchored prior (an agent-proposed
    # assumption no independent fact supports): a guess is worth less than a measured input.
    # 1 turns the down-weighting off; tier D still gives 0.
    "unanchored_prior_weight": "0.5",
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
    note: str | None = None  # why the weight was set to 0 (outlier), if it was
    # Why the method carries no weight (tier D evidence, outlier); None when it has weight.
    exclusion: str | None = None
    # The method rests on an unanchored prior: raw_weight already includes the down-weighting
    # (so the blend node, which records raw weights, stays what lineage recomputes).
    unanchored: bool = False


@dataclass(frozen=True)
class Triangulation:
    range: Range
    methods: tuple[WeightedMethod, ...]
    divergence_flag: bool
    divergence_driver: str | None
    spread_ratio: Decimal
    notes: tuple[str, ...] = ()
    # Methods carrying weight are more than BLEND_SPAN_RATIO apart: the range spans them all
    # (blend.v2) instead of being the weighted mean of their ranges.
    widened: bool = False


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


def weighted_median(items: list[tuple[Decimal, Decimal]]) -> Decimal:
    """Weighted median of (value, weight > 0) pairs. When the cumulative weight reaches
    exactly half at a value, the median is the geometric middle of it and the next value."""
    ordered = sorted(items)
    half = CONTEXT.divide(sum((w for _, w in ordered), Decimal(0)), Decimal(2))
    cumulative = Decimal(0)
    for i, (value, weight) in enumerate(ordered):
        cumulative += weight
        if cumulative > half:
            return value
        if cumulative == half and i + 1 < len(ordered):
            nxt = ordered[i + 1][0]
            return CONTEXT.sqrt(value * nxt) if value > 0 and nxt > 0 else value
    return ordered[-1][0]


def _exclude_outliers(
    weighted: list[WeightedMethod], spread: Decimal
) -> tuple[list[WeightedMethod], tuple[str, ...]]:
    """Weight 0 for methods more than the band ratio from the weighted median (see module
    docstring); unchanged when the setting is off, the spread is small or no method is near
    the median."""
    cfg = _config()
    trigger = Decimal(str(cfg["outlier_trigger_ratio"]))
    band = Decimal(str(cfg["outlier_band_ratio"]))
    positive = [w for w in weighted if w.raw_weight > 0]
    if not cfg["outlier_exclusion"] or spread <= trigger or len(positive) < 3:
        return weighted, ()
    median = weighted_median([(w.range.base, w.raw_weight) for w in positive])
    if median <= 0:
        return weighted, ()

    def inside(w: WeightedMethod) -> bool:
        return CONTEXT.divide(median, band) <= w.range.base <= median * band

    if not any(inside(w) for w in positive):
        return weighted, ()
    notes: list[str] = []
    out: list[WeightedMethod] = []
    for w in weighted:
        if w.raw_weight > 0 and not inside(w):
            note = (
                f"{w.method.replace('_', '-')} excluded from the central value: its base "
                f"{w.range.base:.3g} is more than {band.normalize():f}× from the weighted "
                f"median of the methods ({median:.3g})"
            )
            notes.append(note)
            w = replace(w, raw_weight=Decimal(0), note=note, exclusion=note)
        out.append(w)
    return out, tuple(notes)


def triangulate(
    outcomes: list[MethodOutcome],
    target_year: int,
    unanchored: Collection[str] = (),
) -> Triangulation:
    """`unanchored`: the methods that multiply in an assumption no independent fact supports;
    their weight is multiplied by the `unanchored_prior_weight` setting (default 0.5)."""
    if not outcomes:
        raise InsufficientEvidence("no method produced a result")
    prior_factor = Decimal(str(_config()["unanchored_prior_weight"]))
    weighted: list[WeightedMethod] = []
    for o in outcomes:
        tw = tier_weight(o.node.worst_tier)
        fw, age = freshness_weight(o.node.oldest_period_end, target_year)
        guess = o.method in unanchored
        weighted.append(
            WeightedMethod(
                o.method,
                o.node.range,
                Decimal(0),
                tw * fw * (prior_factor if guess else Decimal(1)),
                o.node.worst_tier,
                age,
                unanchored=guess,
            )
        )
    if sum((w.raw_weight for w in weighted), Decimal(0)) <= 0:
        raise InsufficientEvidence("every method relies on tier D evidence")
    bases = [o.node.range.base for o in outcomes if o.node.range.base > 0]
    spread = CONTEXT.divide(max(bases), min(bases)) if len(bases) >= 2 else Decimal(1)
    weighted, notes = _exclude_outliers(weighted, spread)
    weighted = [_with_reason(w) for w in weighted]
    total_weight = sum((w.raw_weight for w in weighted), Decimal(0))
    weighted = [
        replace(w, weight=quantize(CONTEXT.divide(w.raw_weight, total_weight))) for w in weighted
    ]
    guessed = [w.method.replace("_", "-") for w in weighted if w.unanchored and w.raw_weight > 0]
    factor = Decimal(str(_config()["unanchored_prior_weight"])).normalize()
    if factor != 1 and guessed and any(not w.unanchored and w.raw_weight > 0 for w in weighted):
        notes = (
            *notes,
            f"{', '.join(guessed)} weighted ×{factor:f}: rests on an unanchored assumption "
            "(no independent fact) while another method has anchored inputs",
        )
    blended, widened = blend_range([(w.raw_weight, w.range) for w in weighted])
    combined = blended.quantized()
    if widened:
        notes = (
            *notes,
            f"the methods that carry weight are more than {BLEND_SPAN_RATIO.normalize():f}× "
            "apart, so the range spans all of them; the central value is their weighted mean "
            "and no single method supports it",
        )
    flag = spread > Decimal(str(_config()["divergence_ratio"]))
    driver = None
    if flag:
        central = combined.base
        # Zero-weight comparisons (tier D published figures) never set the central value, so
        # they are never named as the reason the methods disagree.
        counted = {w.method for w in weighted if w.raw_weight > 0 or w.note}
        outlier = max(
            [o for o in outcomes if o.method in counted] or outcomes,
            key=lambda o: (
                abs(CONTEXT.ln(CONTEXT.divide(o.node.range.base, central)))
                if o.node.range.base > 0 and central > 0
                else Decimal(0)
            ),
        )
        driver = _driver(outlier)
        excluded = [w.method.replace("_", "-") for w in weighted if w.note]
        if excluded:
            band = Decimal(str(_config()["outlier_band_ratio"])).normalize()
            suffix = (
                f"; excluded from the central value (more than {band:f}× from the weighted "
                f"median): {', '.join(excluded)}"
            )[:200]
            driver = driver[: 300 - len(suffix)] + suffix
    return Triangulation(combined, tuple(weighted), flag, driver, quantize(spread), notes, widened)


def _with_reason(w: WeightedMethod) -> WeightedMethod:
    """Record why a method without weight has none (outliers already carry their reason)."""
    if w.raw_weight > 0 or w.exclusion:
        return w
    tier = w.tier or "C"
    reason = (
        f"{w.method.replace('_', '-')} carries no weight: its evidence is tier {tier}, "
        "which can never set the central value (shown for comparison only)"
    )
    return replace(w, exclusion=reason)
