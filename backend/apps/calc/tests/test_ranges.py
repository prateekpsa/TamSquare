from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from apps.calc.ranges import Range, RangeError, monte_carlo, product, total

# Three-decimal values built from integers: cheap to generate, exact as Decimals.
_num = st.integers(min_value=-(10**9), max_value=10**9).map(lambda i: Decimal(i) / 1000)
_pos = st.integers(min_value=1, max_value=10**9).map(lambda i: Decimal(i) / 1000)


@st.composite
def ranges(draw: st.DrawFn, values: st.SearchStrategy[Decimal] = _num) -> Range:
    a, b, c = sorted(draw(st.lists(values, min_size=3, max_size=3)))
    return Range(a, b, c)


@given(ranges(), ranges())
def test_arithmetic_keeps_ranges_ordered(x: Range, y: Range) -> None:
    for r in (x + y, x - y, x * y):
        assert r.low <= r.base <= r.high


@given(ranges(), ranges(_pos))
def test_division_by_positive_range_keeps_order(x: Range, y: Range) -> None:
    r = x / y
    assert r.low <= r.base <= r.high


@given(ranges(_pos), st.integers(min_value=1, max_value=100_000).map(lambda i: Decimal(i) / 100))
def test_scaling_an_input_scales_the_output(x: Range, k: Decimal) -> None:
    scaled = (x * Range.point(2)).scale(k)
    direct = x.scale(k * 2)
    assert scaled.quantized() == direct.quantized()


def test_product_and_total() -> None:
    assert product([Range.of(1, 2, 3), Range.of(10, 10, 10)]) == Range.of(10, 20, 30)
    assert total([Range.of(1, 2, 3), Range.of(4, 5, 6)]) == Range.of(5, 7, 9)


def test_unordered_range_and_zero_division_are_rejected() -> None:
    with pytest.raises(RangeError):
        Range.of(3, 2, 1)
    with pytest.raises(RangeError):
        Range.of(1, 1, 1) / Range.of(-1, 1, 2)


def test_percent_and_api_output() -> None:
    assert Range.of(20, 30, 40).percent() == Range.of("0.2", "0.3", "0.4")
    assert Range.of("1.0000004", 2, 3).as_api() == {
        "low": "1.000000",
        "base": "2.000000",
        "high": "3.000000",
    }


def test_monte_carlo_is_reproducible() -> None:
    inputs = {"a": Range.of(80, 100, 120), "b": Range.of(1, 2, 3)}

    def fn(d: Mapping[str, np.ndarray]) -> np.ndarray:
        return d["a"] * d["b"]

    first = monte_carlo(fn, inputs, samples=5000)
    second = monte_carlo(fn, inputs, samples=5000)
    assert first == second
    assert first.p10 < first.p50 < first.p90
