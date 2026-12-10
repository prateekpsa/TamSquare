"""Decimal helpers: values are NUMERIC(30, 6) in the database and strings in the API."""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Context, Decimal, InvalidOperation

SCALE = Decimal("0.000001")
# Enough precision for 24 integer digits + 6 decimals with headroom for intermediate maths.
CONTEXT = Context(prec=50, rounding=ROUND_HALF_EVEN)


def to_decimal(value: object) -> Decimal:
    """Convert API/JSON values to Decimal without going through float."""
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, bool):
        raise TypeError("booleans are not numbers here")
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, float):
        result = Decimal(repr(value))  # shortest round-trip text, not the binary expansion
    elif isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        try:
            result = Decimal(cleaned)
        except InvalidOperation as exc:
            raise ValueError(f"not a number: {value!r}") from exc
    else:
        raise TypeError(f"cannot convert {type(value).__name__} to Decimal")
    if not result.is_finite():
        raise ValueError("value must be finite")
    return result


def quantize(value: Decimal) -> Decimal:
    """Round to the 6 decimal places stored in the database."""
    return value.quantize(SCALE, context=CONTEXT)


def to_api(value: Decimal | None) -> str | None:
    """Decimal → fixed-point string with 6 decimals (`"12345.678900"`)."""
    if value is None:
        return None
    return f"{quantize(value):f}"
