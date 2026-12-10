"""SOM formulas: som.top_down.v1 (SAM × achievable share) and som.bottom_up.v1."""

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
from apps.calc.ranges import Range, total


def _top_down(inputs: Mapping[str, list[Range]]) -> Range:
    return total(inputs["sam"]) * inputs["achievable_share"][0].percent()


def _bottom_up(inputs: Mapping[str, list[Range]]) -> Range:
    return (
        total(inputs["reachable_customers"])
        * inputs["conversion_rate"][0].percent()
        * total(inputs["revenue_per_customer"])
    )


SOM_TOP_DOWN_V1 = register(
    Formula(
        id="som.top_down.v1",
        measure="SOM",
        method="top_down",
        route="top_down",
        label="SOM top-down: SAM × achievable share over the horizon",
        expression="SAM × achievable_share",
        inputs=(
            InputSpec("sam", "SAM", MONEY),
            InputSpec("achievable_share", "Share achievable within the horizon", PERCENT),
        ),
        output_unit="money",
        fn=_top_down,
    )
)

SOM_BOTTOM_UP_V1 = register(
    Formula(
        id="som.bottom_up.v1",
        measure="SOM",
        method="bottom_up",
        route="bottom_up",
        label="SOM bottom-up: reachable customers × conversion × revenue per customer",
        expression="reachable_customers × conversion_rate × revenue_per_customer",
        inputs=(
            InputSpec("reachable_customers", "Customers reachable", COUNT_UNITS, multiple=True),
            InputSpec("conversion_rate", "Conversion rate within the horizon", PERCENT),
            InputSpec("revenue_per_customer", "Annual revenue per customer", MONEY),
        ),
        output_unit="money",
        fn=_bottom_up,
    )
)
