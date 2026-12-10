"""Exchange-rate formulas: fx.invert.v1 turns a FROM-per-TO rate into TO-per-FROM.

Official rates are published as local currency per USD (e.g. INR per USD). The pipeline's
conversion (fx.convert.v1, calc/engine.convert_node) needs TO per 1 FROM, so a USD estimate
using an INR fact first inverts the rate as a traced node: output = 1 / rate, with
low = 1 / high and high = 1 / low so the range stays ordered.
"""

from __future__ import annotations

from collections.abc import Mapping

from apps.calc.formulas.registry import Formula, InputSpec, register
from apps.calc.ranges import Range

RATIO = frozenset({"ratio"})


def _invert(inputs: Mapping[str, list[Range]]) -> Range:
    rate = inputs["rate"][0]
    if rate.low <= 0:
        raise ValueError("exchange rate must be positive")
    return Range.point(1) / rate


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
