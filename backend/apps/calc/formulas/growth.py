"""Year adjustment of a published figure: growth_adjust.v1.

A market report quotes its size for one year (often a forecast five or ten years out) while the
estimate is for another. Moving the figure to the target year is an explicit, traced step:

    adjusted = value × (1 + growth_rate / 100) ^ years        years = target year − figure year

so a 2030 forecast taken back to 2026 has years = −4 (discounted at the report's own CAGR) and a
2023 figure taken forward to 2026 has years = +3. `growth_rate` is the report's stated
compound annual growth rate (a fact) and `years` is calendar arithmetic recorded as an assumption
(default origin), so both are visible in the lineage and can be reviewed. The exponent is a
whole number of years of at most MAX_YEARS.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

from apps.calc.formulas.registry import COUNT_UNITS, MONEY, PERCENT, Formula, InputSpec, register
from apps.calc.ranges import Range
from core.decimal_utils import CONTEXT

MAX_YEARS = 60


def _whole_years(years: Range) -> list[int]:
    out = []
    for value in (years.low, years.base, years.high):
        if value != value.to_integral_value() or abs(value) > MAX_YEARS:
            raise ValueError(f"years must be a whole number within ±{MAX_YEARS}")
        out.append(int(value))
    return out


def _growth_adjust(inputs: Mapping[str, list[Range]]) -> Range:
    value = inputs["value"][0]
    rate = inputs["growth_rate"][0].percent()
    years = inputs["years"][0]
    n_low, n_base, n_high = _whole_years(years)
    one = Decimal(1)
    low_r, base_r, high_r = (CONTEXT.add(one, r) for r in (rate.low, rate.base, rate.high))
    if low_r <= 0:
        raise ValueError("growth rate must be above −100%")
    # (1 + g)^n is monotone in g and in n for 1 + g > 0, so its extremes are at the corners.
    corners = [CONTEXT.power(r, n) for r in (low_r, high_r) for n in (n_low, n_high)]
    base = CONTEXT.power(base_r, n_base)
    factor = Range(min(*corners, base), base, max(*corners, base))
    return value * factor


GROWTH_ADJUST_V1 = register(
    Formula(
        id="growth_adjust.v1",
        measure="ANY",
        method="growth",
        route=None,
        label="Published figure brought to the target year at the report's growth rate",
        expression="value × (1 + growth_rate)^years",
        inputs=(
            InputSpec("value", "Figure for the report's year", MONEY),
            InputSpec("growth_rate", "Annual growth rate (CAGR)", PERCENT),
            InputSpec("years", "Target year − figure year", COUNT_UNITS),
        ),
        output_unit="money",
        fn=_growth_adjust,
    )
)
