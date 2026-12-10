"""Low / base / high ranges and how they propagate (architecture.md §4.7).

Arithmetic is interval arithmetic on Decimals: a product's low is the smallest of the corner
products, so ranges stay ordered for any signs. An optional Monte Carlo mode (seeded, so
reproducible) gives percentile ranges for correlated-free inputs.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal

import numpy as np

from core.decimal_utils import CONTEXT, quantize, to_decimal

ZERO = Decimal(0)
ONE = Decimal(1)
HUNDRED = Decimal(100)


class RangeError(ValueError):
    pass


@dataclass(frozen=True)
class Range:
    low: Decimal
    base: Decimal
    high: Decimal

    def __post_init__(self) -> None:
        if not (self.low <= self.base <= self.high):
            raise RangeError(f"range not ordered: {self.low} ≤ {self.base} ≤ {self.high}")

    # --- constructors -----------------------------------------------------------------
    @classmethod
    def point(cls, value: object) -> Range:
        v = to_decimal(value)
        return cls(v, v, v)

    @classmethod
    def of(cls, low: object, base: object, high: object) -> Range:
        return cls(to_decimal(low), to_decimal(base), to_decimal(high))

    # --- arithmetic -------------------------------------------------------------------
    def __add__(self, other: Range) -> Range:
        return Range(
            CONTEXT.add(self.low, other.low),
            CONTEXT.add(self.base, other.base),
            CONTEXT.add(self.high, other.high),
        )

    def __sub__(self, other: Range) -> Range:
        return Range(
            CONTEXT.subtract(self.low, other.high),
            CONTEXT.subtract(self.base, other.base),
            CONTEXT.subtract(self.high, other.low),
        )

    def __mul__(self, other: Range) -> Range:
        corners = [
            CONTEXT.multiply(a, b) for a in (self.low, self.high) for b in (other.low, other.high)
        ]
        base = CONTEXT.multiply(self.base, other.base)
        return Range(min(*corners, base), base, max(*corners, base))

    def __truediv__(self, other: Range) -> Range:
        if other.low <= ZERO <= other.high:
            raise RangeError("cannot divide by a range that includes zero")
        corners = [
            CONTEXT.divide(a, b) for a in (self.low, self.high) for b in (other.low, other.high)
        ]
        base = CONTEXT.divide(self.base, other.base)
        return Range(min(*corners, base), base, max(*corners, base))

    def scale(self, factor: Decimal) -> Range:
        return self * Range.point(factor)

    def percent(self) -> Range:
        """Percent (0–100) → fraction (0–1)."""
        return Range(
            CONTEXT.divide(self.low, HUNDRED),
            CONTEXT.divide(self.base, HUNDRED),
            CONTEXT.divide(self.high, HUNDRED),
        )

    def clamp_low(self, floor: Decimal = ZERO) -> Range:
        return Range(max(self.low, floor), max(self.base, floor), max(self.high, floor))

    # --- helpers ----------------------------------------------------------------------
    def quantized(self) -> Range:
        return Range(quantize(self.low), quantize(self.base), quantize(self.high))

    @property
    def is_point(self) -> bool:
        return self.low == self.base == self.high

    def spread_ratio(self) -> Decimal:
        """high / low (∞ represented as a large number when low is 0)."""
        if self.low <= ZERO:
            return Decimal("1e12")
        return CONTEXT.divide(self.high, self.low)

    def as_api(self) -> dict[str, str]:
        q = self.quantized()
        return {"low": f"{q.low:f}", "base": f"{q.base:f}", "high": f"{q.high:f}"}


def product(ranges: list[Range]) -> Range:
    result = Range.point(1)
    for r in ranges:
        result = result * r
    return result


def total(ranges: list[Range]) -> Range:
    result = Range.point(0)
    for r in ranges:
        result = result + r
    return result


# --- Monte Carlo (optional) --------------------------------------------------------------

ArrayFn = Callable[[Mapping[str, np.ndarray]], np.ndarray]


@dataclass(frozen=True)
class MonteCarloResult:
    p10: Decimal
    p50: Decimal
    p90: Decimal
    samples: int
    seed: int

    def as_range(self) -> Range:
        return Range(self.p10, self.p50, self.p90)


def monte_carlo(
    fn: ArrayFn, inputs: Mapping[str, Range], samples: int = 20_000, seed: int = 20261210
) -> MonteCarloResult:
    """Sample each input from a triangular(low, base, high) distribution; return P10/P50/P90.

    Floats are used only inside the simulation; results are rounded to Decimal. The same seed
    always gives the same result.
    """
    rng = np.random.default_rng(seed)
    draws: dict[str, np.ndarray] = {}
    for name, r in inputs.items():
        low, mode, high = float(r.low), float(r.base), float(r.high)
        draws[name] = (
            np.full(samples, mode) if low == high else rng.triangular(low, mode, high, samples)
        )
    values = fn(draws)
    p10, p50, p90 = np.percentile(values, [10, 50, 90])
    return MonteCarloResult(
        quantize(Decimal(repr(float(p10)))),
        quantize(Decimal(repr(float(p50)))),
        quantize(Decimal(repr(float(p90)))),
        samples,
        seed,
    )
