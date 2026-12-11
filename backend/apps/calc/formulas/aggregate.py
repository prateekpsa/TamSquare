"""Aggregation formulas: sum.v1 (geographies of one method), blend.v1 and blend.v2 (triangulated
value).

sum.v1 adds the per-geography results of one method into the method's total.

blend.v1 is the triangulated central range as a traced node, so that SAM top-down can use
"TAM" (and SOM top-down "SAM") as an input. Each input's role is "<method>@<weight>", where
the weight is the method's raw triangulation weight (tier weight × freshness weight, see
calc/triangulate.py). The role carries the weight so the lineage check can recompute the node
from its stored inputs alone: result = Σ wᵢ × methodᵢ / Σ wᵢ, separately for low, base, high.

blend.v2 is the same weighted mean, but when the methods that carry weight are more than
BLEND_SPAN_RATIO apart, the range is widened to span all of them (lowest low to highest high):
a weighted mean of, say, 1.8 and 6 would otherwise be a narrow range that neither method
supports. The base stays the weighted mean. The pipeline uses v2 only when it widens.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation

from apps.calc.formulas.registry import MONEY, Formula, InputSpec, register
from apps.calc.ranges import Range, total
from core.decimal_utils import CONTEXT

BLEND_SEPARATOR = "@"


def blend_role(method: str, weight: Decimal) -> str:
    """Role name for one method in a blend.v1 node, e.g. "bottom_up@0.8"."""
    return f"{method}{BLEND_SEPARATOR}{weight.normalize():f}"


def blend_weight(role: str) -> Decimal:
    _, sep, text = role.rpartition(BLEND_SEPARATOR)
    if not sep:
        raise ValueError(f"blend.v1 role {role!r} must be '<method>{BLEND_SEPARATOR}<weight>'")
    try:
        weight = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"blend.v1 role {role!r} has no numeric weight") from exc
    if not weight.is_finite() or weight < 0:
        raise ValueError(f"blend.v1 role {role!r} has a negative or invalid weight")
    return weight


def _sum(inputs: Mapping[str, list[Range]]) -> Range:
    return total(inputs["part"])


BLEND_SPAN_RATIO = Decimal(2)  # contributing methods further apart than this widen the range


def weighted_mean_range(weighted: Sequence[tuple[Decimal, Range]]) -> Range:
    """Σ wᵢ × rangeᵢ / Σ wᵢ, separately for low, base and high."""
    total_weight = sum((w for w, _ in weighted), Decimal(0))
    if not weighted or total_weight <= 0:
        raise ValueError("a blend needs at least one method with a positive weight")

    def avg(attr: str) -> Decimal:
        return CONTEXT.divide(
            sum((getattr(r, attr) * w for w, r in weighted), Decimal(0)), total_weight
        )

    return Range(avg("low"), avg("base"), avg("high"))


def contributing_spread(weighted: Sequence[tuple[Decimal, Range]]) -> Decimal | None:
    """Highest ÷ lowest base among the methods with a positive weight (1 with fewer than two;
    None, an infinite ratio, when a base is not positive)."""
    bases = [r.base for w, r in weighted if w > 0]
    if len(bases) < 2:
        return Decimal(1)
    if min(bases) <= 0:
        return None
    return CONTEXT.divide(max(bases), min(bases))


def blend_range(weighted: Sequence[tuple[Decimal, Range]]) -> tuple[Range, bool]:
    """(weighted mean, widened to span the contributing methods if they are more than
    BLEND_SPAN_RATIO apart; whether it was widened). Methods with weight 0 are ignored."""
    positive = [(w, r) for w, r in weighted if w > 0]
    mean = weighted_mean_range(positive)
    spread = contributing_spread(positive)
    if len(positive) < 2 or (spread is not None and spread <= BLEND_SPAN_RATIO):
        return mean, False
    low = min(mean.low, *(r.low for _, r in positive))
    high = max(mean.high, *(r.high for _, r in positive))
    return Range(low, mean.base, high), True


def _items(inputs: Mapping[str, list[Range]]) -> list[tuple[Decimal, Range]]:
    return [(blend_weight(role), r) for role, ranges in inputs.items() for r in ranges]


def _blend(inputs: Mapping[str, list[Range]]) -> Range:
    return weighted_mean_range(_items(inputs))


def _blend_v2(inputs: Mapping[str, list[Range]]) -> Range:
    return blend_range(_items(inputs))[0]


SUM_V1 = register(
    Formula(
        id="sum.v1",
        measure="ANY",
        method="sum",
        route=None,
        label="Sum of parts (e.g. geographies of one method)",
        expression="Σ part",
        inputs=(InputSpec("part", "Part to add", MONEY, multiple=True),),
        output_unit="money",
        fn=_sum,
    )
)

BLEND_V1 = register(
    Formula(
        id="blend.v1",
        measure="ANY",
        method="blend",
        route=None,
        label="Triangulated value: weighted mean of method results",
        expression="Σ weight × method / Σ weight (weight = tier weight × freshness weight)",
        # Roles are "<method>@<weight>" (built by the pipeline, not by run_formula).
        inputs=(InputSpec("<method>@<weight>", "Method result", MONEY, multiple=True),),
        output_unit="money",
        fn=_blend,
    )
)

BLEND_V2 = register(
    Formula(
        id="blend.v2",
        measure="ANY",
        method="blend",
        route=None,
        label="Triangulated value: weighted mean, range spanning methods that disagree",
        expression=(
            "Σ weight × method / Σ weight; low/high widened to the lowest low and highest "
            f"high of the methods when they are more than {BLEND_SPAN_RATIO}× apart"
        ),
        inputs=(InputSpec("<method>@<weight>", "Method result", MONEY, multiple=True),),
        output_unit="money",
        fn=_blend_v2,
    )
)
