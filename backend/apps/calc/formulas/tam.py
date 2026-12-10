"""TAM formulas: bottom_up.v1, top_down.v1, supply_side.v1, trade_flow.v1, published.v1.

All money inputs must already be in the estimate's currency (see calc/units.py).
Percent inputs are 0–100.
"""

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


def _share(inputs: Mapping[str, list[Range]], role: str) -> Range:
    """Product of all percent inputs of a role as a fraction; 1 when the role is absent."""
    values = inputs.get(role) or []
    return product([v.percent() for v in values]) if values else Range.point(1)


def _bottom_up(inputs: Mapping[str, list[Range]]) -> Range:
    buyers = total(inputs["buyers"])
    return (
        buyers
        * _share(inputs, "niche_share")
        * _share(inputs, "adoption_share")
        * total(inputs["annual_spend"])
    )


def _top_down(inputs: Mapping[str, list[Range]]) -> Range:
    return (
        total(inputs["parent_market"])
        * _share(inputs, "niche_share")
        * _share(inputs, "segment_share")
    )


def _supply_side(inputs: Mapping[str, list[Range]]) -> Range:
    return total(inputs["supplier_revenue"]) * _share(inputs, "product_share")


def _trade_flow(inputs: Mapping[str, list[Range]]) -> Range:
    apparent = (
        total(inputs["production"])
        + total(inputs.get("imports") or [])
        - total(inputs.get("exports") or [])
    )
    if apparent.base < 0:
        raise ValueError("apparent consumption is negative: check production, imports, exports")
    return apparent.clamp_low() * _share(inputs, "product_share")


def _published(inputs: Mapping[str, list[Range]]) -> Range:
    return total(inputs["published_value"]) * _share(inputs, "scope_adjustment")


BOTTOM_UP_V1 = register(
    Formula(
        id="bottom_up.v1",
        measure="TAM",
        method="bottom_up",
        route=None,
        label="Bottom-up: buyers × shares × annual spend",
        expression="buyers × niche_share × adoption_share × annual_spend",
        inputs=(
            InputSpec("buyers", "Number of potential buyers", COUNT_UNITS, multiple=True),
            InputSpec("niche_share", "Share of buyers in the niche", PERCENT, required=False),
            InputSpec("adoption_share", "Share that could buy", PERCENT, required=False),
            InputSpec("annual_spend", "Annual spend per buyer", MONEY),
        ),
        output_unit="money",
        fn=_bottom_up,
    )
)

TOP_DOWN_V1 = register(
    Formula(
        id="top_down.v1",
        measure="TAM",
        method="top_down",
        route=None,
        label="Top-down: parent market × niche share",
        expression="parent_market × niche_share × segment_share",
        inputs=(
            InputSpec("parent_market", "Parent market or industry value", MONEY, multiple=True),
            InputSpec("niche_share", "Share of the parent that is this market", PERCENT),
            InputSpec("segment_share", "Further segment share", PERCENT, required=False),
        ),
        output_unit="money",
        fn=_top_down,
    )
)

SUPPLY_SIDE_V1 = register(
    Formula(
        id="supply_side.v1",
        measure="TAM",
        method="supply_side",
        route=None,
        label="Supply-side: supplier revenues × product share",
        expression="Σ supplier_revenue × product_share",
        inputs=(
            InputSpec("supplier_revenue", "Revenue of suppliers", MONEY, multiple=True),
            InputSpec(
                "product_share", "Share of revenue from this product", PERCENT, required=False
            ),
        ),
        output_unit="money",
        fn=_supply_side,
    )
)

TRADE_FLOW_V1 = register(
    Formula(
        id="trade_flow.v1",
        measure="TAM",
        method="trade_flow",
        route=None,
        label="Trade flow: production + imports − exports",
        expression="(production + imports − exports) × product_share",
        inputs=(
            InputSpec("production", "Domestic production value", MONEY, multiple=True),
            InputSpec("imports", "Imports", MONEY, required=False, multiple=True),
            InputSpec("exports", "Exports", MONEY, required=False, multiple=True),
            InputSpec("product_share", "Share that is this product", PERCENT, required=False),
        ),
        output_unit="money",
        fn=_trade_flow,
    )
)

PUBLISHED_V1 = register(
    Formula(
        id="published.v1",
        measure="TAM",
        method="published",
        route=None,
        label="Published estimate × scope adjustment",
        expression="published_value × scope_adjustment",
        inputs=(
            InputSpec("published_value", "Published market size", MONEY),
            InputSpec("scope_adjustment", "Scope match to this market", PERCENT, required=False),
        ),
        output_unit="money",
        fn=_published,
    )
)
