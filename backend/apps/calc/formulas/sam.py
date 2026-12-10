"""SAM formulas: sam.top_down.v1 (TAM × segment shares) and sam.bottom_up.v1."""

from __future__ import annotations

from collections.abc import Mapping

from apps.calc.formulas.registry import (
    COUNT_UNITS,
    MONEY,
    PERCENT,
    Formula,
    InputSpec,
    register,
)
from apps.calc.ranges import Range, product, total


def _top_down(inputs: Mapping[str, list[Range]]) -> Range:
    return total(inputs["tam"]) * product([s.percent() for s in inputs["segment_share"]])


def _bottom_up(inputs: Mapping[str, list[Range]]) -> Range:
    adoption = inputs.get("adoption_share") or []
    share = product([a.percent() for a in adoption]) if adoption else Range.point(1)
    return total(inputs["segment_buyers"]) * share * total(inputs["annual_spend"])


SAM_TOP_DOWN_V1 = register(
    Formula(
        id="sam.top_down.v1",
        measure="SAM",
        method="top_down",
        route="top_down",
        label="SAM top-down: TAM × serviceable segment shares",
        expression="TAM × Π segment_share",
        inputs=(
            InputSpec("tam", "TAM", MONEY),
            InputSpec("segment_share", "Serviceable segment share", PERCENT, multiple=True),
        ),
        output_unit="money",
        fn=_top_down,
    )
)

SAM_BOTTOM_UP_V1 = register(
    Formula(
        id="sam.bottom_up.v1",
        measure="SAM",
        method="bottom_up",
        route="bottom_up",
        label="SAM bottom-up: buyers in served segments × adoption × spend",
        expression="segment_buyers × adoption_share × annual_spend",
        inputs=(
            InputSpec("segment_buyers", "Buyers in served segments", COUNT_UNITS, multiple=True),
            InputSpec("adoption_share", "Share that could buy", PERCENT, required=False),
            InputSpec("annual_spend", "Annual spend per buyer", MONEY),
        ),
        output_unit="money",
        fn=_bottom_up,
    )
)
