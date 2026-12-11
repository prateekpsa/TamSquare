"""Checks every LLM-extracted figure must pass before it becomes a fact (security.md §7.2-7.3).

1. value_text occurs in the quote, and the quote occurs in the fetched page text (after
   normalising whitespace, quotes, dashes and case). A number may not match inside a longer
   number ("1.8 billion" does not match "21.8 billion").
2. The value parses (parse_scaled_number) to a positive number with exactly one numeral, and
   agrees with the unit: money needs a currency that matches any symbol or code shown;
   percent needs a percent sign or word; other units must not carry currency or percent.
3. Scope and period are present; the period parses to dates.
4. Scale: a scale word in the quote that value_text leaves out is refused; scale words of other
   languages (Mrd, Mio, …) and the decimal comma are read; an ambiguous scale ("Billion") or
   number format is refused; a money market size below MIN_PLAUSIBLE_MARKET_SIZE is refused
   (the scale was lost). Refusing is preferred to correcting: a value is only scaled when
   value_text itself carries the word.
5. A quote that reads like an instruction to the model is refused (defence in depth).
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from apps.agent.llm.schemas import ExtractedFigure
from apps.calc.units import SCALE_WORDS, parse_scaled_number


class FigureRejected(ValueError):
    """The figure failed validation; the message is the reason."""


@dataclass(frozen=True)
class ValidatedFigure:
    figure: ExtractedFigure
    value: Decimal
    currency: str | None
    period_label: str
    period_start: date
    period_end: date


# --- Text normalisation ----------------------------------------------------------------------

_QUOTES = dict.fromkeys(map(ord, "‘’‚‛′´`"), "'") | dict.fromkeys(map(ord, "“”„‟″«»"), '"')
_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−﹘﹣－"), "-")
_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)
_WS = re.compile(r"\s+")


def normalise_text(text: str) -> str:
    """NFKC, unify quotes and dashes, drop zero-width characters, collapse spaces, lower-case."""
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(_ZERO_WIDTH).translate(_QUOTES).translate(_DASHES)
    return _WS.sub(" ", text).strip().casefold()


def contains(haystack: str, needle: str) -> bool:
    return normalise_text(needle) in normalise_text(haystack)


# Scale words in other languages (German "Mrd."/"Mio.", French "milliards", Spanish "millones",
# Italian/Polish "mld"/"mln", Dutch "miljard"). Only unambiguous ones: "Billion" is 10^12 in
# German and 10^9 in English, so it (and "Bio", "billón") is never read, see _AMBIGUOUS_SCALES.
_FOREIGN_SCALES: dict[str, Decimal] = {
    "mrd": Decimal(10) ** 9,
    "mld": Decimal(10) ** 9,
    "milliarde": Decimal(10) ** 9,
    "milliarden": Decimal(10) ** 9,
    "milliard": Decimal(10) ** 9,
    "milliards": Decimal(10) ** 9,
    "miljard": Decimal(10) ** 9,
    "mio": Decimal(10) ** 6,
    "mln": Decimal(10) ** 6,
    "millionen": Decimal(10) ** 6,
    "millions": Decimal(10) ** 6,
    "millon": Decimal(10) ** 6,
    "millón": Decimal(10) ** 6,
    "millones": Decimal(10) ** 6,
    "miljoen": Decimal(10) ** 6,
}
_AMBIGUOUS_SCALES = frozenset({"bio", "bln", "billionen", "billón", "billon", "billones", "mil"})
_ALL_SCALE_WORDS = "|".join(
    sorted(
        {*SCALE_WORDS, *_FOREIGN_SCALES, *_AMBIGUOUS_SCALES},
        key=len,
        reverse=True,
    )
)
# A scale word right after a number, allowing a currency between ("5.16 EUR bn", "5,16 € Mrd.").
_SCALE_AFTER = re.compile(
    r"(?:\s*(?:us\$|[€$£¥₹₩]|eur|euros?|usd|gbp|inr|chf|jpy|cny))?\s*(" + _ALL_SCALE_WORDS + r")\b"
)


def _value_matches(value_text: str, quote: str) -> list[re.Match[str]]:
    value = normalise_text(value_text)
    if not value:
        return []
    before = r"(?<![0-9])(?<![0-9][.,])" if value[0].isdigit() else ""
    after = r"(?![0-9])(?![.,][0-9])" if value[-1].isdigit() else ""
    return list(re.finditer(before + re.escape(value) + after, normalise_text(quote)))


def value_in_quote(value_text: str, quote: str) -> bool:
    """value_text occurs in quote, not as part of a longer number."""
    return bool(_value_matches(value_text, quote))


def drops_scale_word(value_text: str, quote: str) -> bool:
    """True if every occurrence in the quote is followed by a scale word value_text left out
    ("1.8" quoted from "1.8 billion")."""
    if not normalise_text(value_text)[-1:].isdigit():
        return False
    text = normalise_text(quote)
    matches = _value_matches(value_text, quote)
    return bool(matches) and all(_SCALE_AFTER.match(text, m.end()) for m in matches)


# --- Units and currency ----------------------------------------------------------------------

_NUMERAL = re.compile(r"\d+(?:[.,]\d+)*")
_DOLLAR_CURRENCIES = frozenset({"USD", "AUD", "CAD", "SGD", "NZD", "HKD", "TWD", "MXN"})
_SYMBOLS: dict[str, frozenset[str]] = {
    "$": _DOLLAR_CURRENCIES,
    "₹": frozenset({"INR"}),
    "€": frozenset({"EUR"}),
    "£": frozenset({"GBP"}),
    "¥": frozenset({"JPY", "CNY"}),
    "₩": frozenset({"KRW"}),
}
_WORDS: dict[str, frozenset[str]] = {
    "rs": frozenset({"INR"}),
    "inr": frozenset({"INR"}),
    "rupee": frozenset({"INR"}),
    "rupees": frozenset({"INR"}),
    "dollar": _DOLLAR_CURRENCIES,
    "dollars": _DOLLAR_CURRENCIES,
    "euro": frozenset({"EUR"}),
    "euros": frozenset({"EUR"}),
    "pound": frozenset({"GBP"}),
    "pounds": frozenset({"GBP"}),
    "sterling": frozenset({"GBP"}),
    "yen": frozenset({"JPY"}),
    "yuan": frozenset({"CNY"}),
    "rmb": frozenset({"CNY"}),
}
_ISO_CODES = frozenset(
    {
        "USD", "EUR", "GBP", "INR", "JPY", "CNY", "AUD", "CAD", "SGD", "NZD", "HKD", "CHF",
        "SEK", "NOK", "DKK", "KRW", "BRL", "MXN", "ZAR", "AED", "SAR", "TWD", "IDR", "THB",
        "MYR", "PHP", "VND", "PLN", "TRY", "RUB", "ILS", "EGP", "NGN", "KES",
    }
)  # fmt: skip
_CODE_RE = re.compile(r"(?<![A-Za-z])([A-Z]{3})(?![A-Za-z])")
_WORD_RE = re.compile(r"[a-z]+")
_PERCENT_RE = re.compile(r"%|\bper ?cent\b|\bpercentage points?\b", re.IGNORECASE)


def currency_markers(text: str) -> list[frozenset[str]]:
    """Each currency symbol, ISO code or currency word in `text`, as the set it could mean."""
    found: list[frozenset[str]] = []
    for symbol, codes in _SYMBOLS.items():
        if symbol in text:
            found.append(codes)
    for code in _CODE_RE.findall(text.replace("US$", "USD ")):
        if code in _ISO_CODES:
            found.append(frozenset({code}))
    for word in _WORD_RE.findall(text.lower()):
        if word in _WORDS:
            found.append(_WORDS[word])
    return found


def _check_unit(fig: ExtractedFigure, value: Decimal) -> str | None:
    """Returns the currency to store (money only). Raises FigureRejected on a mismatch."""
    has_percent = bool(_PERCENT_RE.search(fig.value_text))
    markers = currency_markers(fig.value_text)
    if fig.unit == "money":
        if not fig.currency:
            raise FigureRejected("money figure without a currency")
        if has_percent:
            raise FigureRejected("money figure written as a percentage")
        if markers:
            if any(fig.currency not in m for m in markers):
                raise FigureRejected("currency does not match the symbol or code in the value")
        elif not any(fig.currency in m for m in currency_markers(fig.quote)):
            raise FigureRejected("currency is not stated in the value or the quote")
        return fig.currency
    if markers:
        raise FigureRejected(f"unit {fig.unit} but the value carries a currency")
    if fig.unit == "percent":
        if not has_percent:
            raise FigureRejected("percent figure without a percent sign or word")
        if value > 100 and fig.figure_type != "growth_rate":
            raise FigureRejected("percentage above 100")
    elif has_percent:
        raise FigureRejected(f"unit {fig.unit} but the value is a percentage")
    return None


# --- Scale ---------------------------------------------------------------------------------

# A single comma followed by one or two digits is a decimal comma ("5,16 Mrd. €"); thousands
# groups have three digits ("5,160"). Optional dotted thousands groups ("1.234,5").
_EU_DECIMAL = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{1,2}")
_AMBIGUOUS_GROUP = re.compile(r"\d{1,3}[.,]\d{3}")
_WORD_AFTER = re.compile(r"\s*(?:us\$|[€$£¥₹₩]|eur|euros?|usd|gbp|inr|chf|jpy|cny)?\s*([^\W\d_]+)")

# A market size below this (in the currency's own units) means the scale word was lost: no
# published market report states a market that small in a currency, even a niche one.
MIN_PLAUSIBLE_MARKET_SIZE = Decimal(100_000)


def scaled_value(value_text: str) -> Decimal:
    """parse_scaled_number plus what it cannot read: a decimal comma ("5,16 Mrd. €") and scale
    words of other languages (Mrd, Mio, milliards, millones, …). Raises FigureRejected when the
    scale or the number format is ambiguous, rather than guess ("5.160 Mio", "Billion")."""
    numeral = _NUMERAL.search(value_text)
    if numeral is None:
        raise FigureRejected("value_text is not a number")
    text = numeral.group()
    word_match = _WORD_AFTER.match(normalise_text(value_text[numeral.end() :]))
    word = word_match.group(1) if word_match else ""
    if word in _AMBIGUOUS_SCALES:
        raise FigureRejected(
            f"scale word {word!r} is ambiguous (10^9 or 10^12, depending on language)"
        )
    foreign = word in _FOREIGN_SCALES and word not in SCALE_WORDS
    if _EU_DECIMAL.fullmatch(text):
        number = Decimal(text.replace(".", "").replace(",", "."))
    elif foreign and _AMBIGUOUS_GROUP.fullmatch(text):
        raise FigureRejected(f"number format of {text!r} is ambiguous (decimal or thousands)")
    else:
        number = parse_scaled_number(text)
    return number * (SCALE_WORDS.get(word) or _FOREIGN_SCALES.get(word) or Decimal(1))


def _check_scale(fig: ExtractedFigure, value: Decimal) -> None:
    """A market size this small means the scale was lost (EUR 5.16K for "EUR 5.16 billion")."""
    if (
        fig.unit == "money"
        and fig.figure_type == "market_size"
        and value < MIN_PLAUSIBLE_MARKET_SIZE
    ):
        raise FigureRejected(
            f"market size {value} {fig.currency or ''} is implausibly small: the unit scale "
            "(million, billion, Mrd., crore, …) was probably lost"
        )


# --- Periods ---------------------------------------------------------------------------------

_MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name} | {
    name.lower(): i for i, name in enumerate(calendar.month_abbr) if name
}
_YEAR = r"(19[5-9]\d|20\d\d|2100)"


def _year_span(y: int) -> tuple[date, date]:
    return date(y, 1, 1), date(y, 12, 31)


def _month_span(y: int, m: int) -> tuple[date, date]:
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def parse_period(text: str) -> tuple[str, date, date]:
    """'2024', 'FY2023-24', 'Q2 2025', '2025Q2', 'H1 2024', '2026-03', 'March 2026' → dates.

    Fiscal years written FYyyyy-yy follow the April-March convention (India); a single
    'FY2024' is treated as the calendar year. Multi-year ranges are rejected.
    """
    t = normalise_text(text).replace("fiscal year", "fy").replace("financial year", "fy")
    if m := re.search(r"\bfy\s?'?" + _YEAR + r"\s?[-/]\s?(\d{2}|\d{4})\b", t):
        start_year = int(m.group(1))
        tail = int(m.group(2))
        end_year = tail if tail > 99 else (start_year // 100) * 100 + tail
        if end_year != start_year + 1:
            raise FigureRejected("fiscal year span is not one year")
        return (
            f"FY{start_year}-{end_year % 100:02d}",
            date(start_year, 4, 1),
            date(end_year, 3, 31),
        )
    if m := re.search(r"\bfy\s?'?" + _YEAR + r"\b", t):
        y = int(m.group(1))
        return (f"FY{y}", *_year_span(y))
    if m := re.search(r"\b" + _YEAR + r"-(0[1-9]|1[0-2])\b", t):
        y, mo = int(m.group(1)), int(m.group(2))
        return (f"{y}-{mo:02d}", *_month_span(y, mo))
    if m := re.search(r"\b" + _YEAR + r"\s?[-/]\s?(\d{2}|\d{4})\b", t):
        raise FigureRejected("period is a range of years")
    if (m := re.search(r"\bq([1-4])\s?[-/ ]?\s?" + _YEAR + r"\b", t)) or (
        m := re.search(r"\b" + _YEAR + r"\s?[-/ ]?\s?q([1-4])\b", t)
    ):
        groups = m.groups()
        q, y = (
            (int(groups[0]), int(groups[1]))
            if len(groups[0]) == 1
            else (
                int(groups[1]),
                int(groups[0]),
            )
        )
        start = _month_span(y, 3 * q - 2)[0]
        end = _month_span(y, 3 * q)[1]
        return f"{y}Q{q}", start, end
    if (m := re.search(r"\bh([12])\s?[-/ ]?\s?" + _YEAR + r"\b", t)) or (
        m := re.search(r"\b" + _YEAR + r"\s?[-/ ]?\s?h([12])\b", t)
    ):
        groups = m.groups()
        h, y = (
            (int(groups[0]), int(groups[1]))
            if len(groups[0]) == 1
            else (
                int(groups[1]),
                int(groups[0]),
            )
        )
        start = _month_span(y, 1 if h == 1 else 7)[0]
        end = _month_span(y, 6 if h == 1 else 12)[1]
        return f"{y}H{h}", start, end
    for word, mo in _MONTHS.items():
        if mm := re.search(r"\b" + word + r"\.?,?\s+" + _YEAR + r"\b", t):
            y = int(mm.group(1))
            return (f"{y}-{mo:02d}", *_month_span(y, mo))
    years = set(re.findall(r"\b" + _YEAR + r"\b", t))
    if len(years) == 1:
        y = int(years.pop())
        return (str(y), *_year_span(y))
    if not years:
        raise FigureRejected("period has no year")
    raise FigureRejected("period names more than one year")


_SPAN_RE = re.compile(r"\b" + _YEAR + r"\s?(?:-|to|through|until|/)\s?(" + _YEAR + r"|\d{2})\b")
MAX_GROWTH_SPAN_YEARS = 20


def parse_growth_period(text: str) -> tuple[str, date, date]:
    """The span a growth rate (CAGR) covers: '2025-2030', '2025 to 2030' and '2025-30' are
    accepted (first January to last December); anything else is read like any other period."""
    t = normalise_text(text)
    if m := _SPAN_RE.search(t):
        start = int(m.group(1))
        tail = int(m.group(2))
        end = tail if tail > 99 else (start // 100) * 100 + tail
        if not 0 < end - start <= MAX_GROWTH_SPAN_YEARS:
            raise FigureRejected("growth period is not a span of 1-20 years")
        return f"{start}-{end}", date(start, 1, 1), date(end, 12, 31)
    return parse_period(text)


_DECLINE_RE = re.compile(
    r"\b(declin\w*|decreas\w*|contract\w*|shrink\w*|shrank|fall\w*|fell|drop\w*|negative"
    r")\b"
)


def _check_growth_sign(fig: ExtractedFigure) -> None:
    """Values are read without a sign, so a falling market would be stored as growth: refuse."""
    if fig.value_text.strip()[:1] in "-−–—(":
        raise FigureRejected("growth rate is negative")
    if _DECLINE_RE.search(normalise_text(fig.quote)):
        raise FigureRejected("growth rate may be a decline (the quote speaks of a decrease)")


# --- Injection markers -----------------------------------------------------------------------

_INSTRUCTION_RE = re.compile(
    r"ignore (all |any )?(the )?(previous|prior|above)|disregard (all |the )?(previous|prior|above)"
    r"|system prompt|you are (now )?an? (ai|assistant|language model)|\bset (the )?value\b"
    r"|new instructions|<\s*/?\s*untrusted_content",
    re.IGNORECASE,
)


def looks_like_instruction(text: str) -> bool:
    return _INSTRUCTION_RE.search(normalise_text(text)) is not None


# --- Entry point -----------------------------------------------------------------------------

_PLACEHOLDER_VALUES = frozenset({"n/a", "na", "none", "unknown", "not stated", "unspecified", "-"})


def validate_figure(fig: ExtractedFigure, page_text: str) -> ValidatedFigure:
    """Return the validated figure or raise FigureRejected(reason)."""
    scope = fig.scope.strip()
    if not scope or normalise_text(scope) in _PLACEHOLDER_VALUES:
        raise FigureRejected("scope is missing")
    if not fig.period.strip() or normalise_text(fig.period) in _PLACEHOLDER_VALUES:
        raise FigureRejected("period is missing")
    numerals = _NUMERAL.findall(fig.value_text)
    if len(numerals) != 1:
        raise FigureRejected("value_text must contain exactly one number")
    if not value_in_quote(fig.value_text, fig.quote):
        raise FigureRejected("value_text does not occur in the quote")
    if drops_scale_word(fig.value_text, fig.quote):
        raise FigureRejected("value_text leaves out the scale word (million, crore, …)")
    if not contains(page_text, fig.quote):
        raise FigureRejected("quote does not occur in the page text")
    if looks_like_instruction(fig.quote):
        raise FigureRejected("quote reads like an instruction, not a statement of fact")
    try:
        value = scaled_value(fig.value_text)
    except FigureRejected:
        raise
    except ValueError as exc:
        raise FigureRejected("value_text is not a number") from exc
    if value <= 0:
        raise FigureRejected("value must be positive")
    currency = _check_unit(fig, value)
    _check_scale(fig, value)
    if fig.figure_type == "growth_rate":
        _check_growth_sign(fig)
        label, start, end = parse_growth_period(fig.period)
    else:
        label, start, end = parse_period(fig.period)
    return ValidatedFigure(
        figure=fig,
        value=value,
        currency=currency,
        period_label=label[:20],
        period_start=start,
        period_end=end,
    )
