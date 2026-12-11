"""Exchange-rate formulas: fx.convert.v1 (amount × rate) and fx.invert.v1 (1 / rate).

fx.convert.v1 converts money in FROM into TO with a rate in TO per 1 FROM. It is the one
formula whose money input is not in the estimate's currency, so the pipeline builds it with
calc/engine.convert_node (which checks the amount's own currency) rather than run_formula;
the lineage check recomputes it from the registry like any other node.

Official rates are published as local currency per USD (e.g. INR per USD), so a USD estimate
using an INR fact first inverts the rate as a traced node with fx.invert.v1:
output = 1 / rate, with low = 1 / high and high = 1 / low so the range stays ordered.
"""

from __future__ import annotations

from collections.abc import Mapping

from apps.calc.formulas.registry import MONEY, Formula, InputSpec, register
from apps.calc.ranges import Range
from apps.calc.units import convert_currency

RATIO = frozenset({"ratio"})


def _convert(inputs: Mapping[str, list[Range]]) -> Range:
    return convert_currency(inputs["amount"][0], inputs["fx_rate"][0])


def _invert(inputs: Mapping[str, list[Range]]) -> Range:
    rate = inputs["rate"][0]
    if rate.low <= 0:
        raise ValueError("exchange rate must be positive")
    return Range.point(1) / rate


FX_CONVERT_V1 = register(
    Formula(
        id="fx.convert.v1",
        measure="ANY",
        method="fx",
        route=None,
        label="Currency conversion (amount in FROM × TO per 1 FROM)",
        expression="amount × fx_rate",
        inputs=(
            InputSpec("amount", "Amount in the source currency", MONEY),
            InputSpec("fx_rate", "Exchange rate (TO per 1 FROM)", RATIO),
        ),
        output_unit="money",
        fn=_convert,
    )
)

FX_INVERT_V1 = register(
    Formula(
        id="fx.invert.v1",
        measure="ANY",
        method="fx",
        route=None,
        label="Inverted exchange rate (TO per FROM from FROM per TO)",
        expression="1 / rate",
        inputs=(InputSpec("rate", "Exchange rate to invert", RATIO),),
        output_unit="ratio",
        fn=_invert,
    )
)
