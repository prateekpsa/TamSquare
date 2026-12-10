"""Unit and currency normalisation.

Currency conversion is itself a calc node: the exchange rate is a fact (or an assumption), so
the converted value stays traceable. Scale words ("billion", "lakh") are parsed for quote
validation of web figures.
"""

from __future__ import annotations

import re
from decimal import Decimal

from apps.calc.ranges import Range
from apps.calc.values import CalcValue
from core.decimal_utils import to_decimal


class UnitMismatch(ValueError):
    pass


SCALE_WORDS: dict[str, Decimal] = {
    "thousand": Decimal(10) ** 3,
    "k": Decimal(10) ** 3,
    "lakh": Decimal(10) ** 5,
    "lakhs": Decimal(10) ** 5,
    "lac": Decimal(10) ** 5,
    "million": Decimal(10) ** 6,
    "mn": Decimal(10) ** 6,
    "m": Decimal(10) ** 6,
    "crore": Decimal(10) ** 7,
    "crores": Decimal(10) ** 7,
    "cr": Decimal(10) ** 7,
    "billion": Decimal(10) ** 9,
    "bn": Decimal(10) ** 9,
    "b": Decimal(10) ** 9,
    "trillion": Decimal(10) ** 12,
    "tn": Decimal(10) ** 12,
}

_NUMBER_WITH_SCALE = re.compile(
    r"(?P<number>\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(?P<scale>[a-zA-Z]+)?"
)


def parse_scaled_number(text: str) -> Decimal:
    """'1.8 billion' → 1800000000; '₹4,500 crore' → 45000000000; '12,345' → 12345."""
    match = _NUMBER_WITH_SCALE.search(text)
    if not match:
        raise ValueError(f"no number in {text!r}")
    number = to_decimal(match.group("number"))
    scale_word = (match.group("scale") or "").lower()
    return number * SCALE_WORDS.get(scale_word, Decimal(1))


def require_unit(value: CalcValue, allowed: frozenset[str], role: str) -> None:
    if value.unit not in allowed:
        raise UnitMismatch(
            f"input {role!r} ({value.label}) has unit {value.unit!r}; "
            f"expected one of {sorted(allowed)}"
        )


def require_currency(value: CalcValue, currency: str, role: str) -> None:
    if value.unit == "money" and value.currency != currency:
        raise UnitMismatch(
            f"input {role!r} ({value.label}) is in {value.currency}; convert to {currency} first"
        )


def convert_currency(amount: Range, rate: Range) -> Range:
    """amount (in FROM) × rate (TO per 1 FROM)."""
    if rate.low <= 0:
        raise UnitMismatch("exchange rate must be positive")
    return amount * rate


def rescale(amount: Range, factor: object) -> Range:
    return amount.scale(to_decimal(factor))
