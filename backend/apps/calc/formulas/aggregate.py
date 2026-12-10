"""Aggregation formulas: sum.v1 (geographies of one method) and blend.v1 (triangulated value).

sum.v1 adds the per-geography results of one method into the method's total.

blend.v1 is the triangulated central range as a traced node, so that SAM top-down can use
"TAM" (and SOM top-down "SAM") as an input. Each input's role is "<method>@<weight>", where
the weight is the method's raw triangulation weight (tier weight × freshness weight, see
calc/triangulate.py). The role carries the weight so the lineage check can recompute the node
from its stored inputs alone: result = Σ wᵢ × methodᵢ / Σ wᵢ, separately for low, base, high.
"""

from __future__ import annotations

from collections.abc import Mapping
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


def _blend(inputs: Mapping[str, list[Range]]) -> Range:
    weighted = [(blend_weight(role), r) for role, ranges in inputs.items() for r in ranges]
    total_weight = sum((w for w, _ in weighted), Decimal(0))
    if not weighted or total_weight <= 0:
        raise ValueError("blend.v1 needs at least one method with a positive weight")

    def avg(attr: str) -> Decimal:
        return CONTEXT.divide(
            sum((getattr(r, attr) * w for w, r in weighted), Decimal(0)), total_weight
        )

    return Range(avg("low"), avg("base"), avg("high"))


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
