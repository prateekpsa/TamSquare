"""Value-in-quote and quote-in-page validation, scaled numbers, units and periods."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from apps.agent.llm.schemas import ExtractedFigure
from apps.evidence.validate import FigureRejected, parse_period, validate_figure

PAGE = (
    "Market overview\n"
    "India’s veterinary services market reached ₹4,500 crore in FY2023–24, "
    "according to the industry body.\n"
    "The global veterinary software market was valued at USD 1.8 billion in 2025.\n"
    "About 38%   of clinics in the US used cloud software in 2024.\n"
    "Competitor revenue reached USD 21.8 billion in 2025.\n"
    "There were 32,000 veterinary clinics in the United States in 2023.\n"
)


def fig(**overrides: Any) -> ExtractedFigure:
    data: dict[str, Any] = {
        "value_text": "USD 1.8 billion",
        "unit": "money",
        "currency": "USD",
        "figure_type": "market_size",
        "scope": "Global veterinary software market",
        "period": "2025",
        "geography": "WLD",
        "quote": "The global veterinary software market was valued at USD 1.8 billion in 2025.",
    }
    data.update(overrides)
    return ExtractedFigure.model_validate(data)


def test_usd_billion_is_scaled() -> None:
    result = validate_figure(fig(), PAGE)
    assert result.value == Decimal("1800000000")
    assert result.currency == "USD"
    assert (result.period_label, result.period_start, result.period_end) == (
        "2025",
        date(2025, 1, 1),
        date(2025, 12, 31),
    )


def test_rupee_crore_with_typographic_quotes_and_dashes() -> None:
    result = validate_figure(
        fig(
            value_text="₹4,500 crore",
            currency="INR",
            scope="India veterinary services market",
            period="FY2023-24",
            geography="IN",
            # Straight apostrophe and hyphen; the page has a curly apostrophe and an en dash.
            quote="India's veterinary services market reached ₹4,500 crore in FY2023-24, "
            "according to the industry body.",
        ),
        PAGE,
    )
    assert result.value == Decimal("45000000000")
    assert result.currency == "INR"
    assert result.period_label == "FY2023-24"
    assert (result.period_start, result.period_end) == (date(2023, 4, 1), date(2024, 3, 31))


def test_quote_matching_ignores_case_and_whitespace() -> None:
    result = validate_figure(
        fig(
            value_text="38%",
            unit="percent",
            currency=None,
            figure_type="adoption_rate",
            scope="Share of US clinics using cloud software",
            period="2024",
            quote="about 38% of clinics in the US used CLOUD software in 2024.",
        ),
        PAGE,
    )
    assert result.value == Decimal("38")


def test_count_without_currency() -> None:
    result = validate_figure(
        fig(
            value_text="32,000",
            unit="count",
            currency=None,
            figure_type="count",
            scope="Veterinary clinics in the United States",
            period="2023",
            quote="There were 32,000 veterinary clinics in the United States in 2023.",
        ),
        PAGE,
    )
    assert result.value == Decimal("32000")


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"value_text": "USD 2.1 billion"}, "does not occur in the quote"),
        # "1.8 billion" must not match inside "21.8 billion"
        (
            {
                "value_text": "1.8 billion",
                "quote": "Competitor revenue reached USD 21.8 billion in 2025.",
            },
            "does not occur in the quote",
        ),
        (
            {"quote": "The global veterinary software market was valued at USD 1.8 billion."},
            "quote does not occur in the page",
        ),
        ({"value_text": "1.8"}, "scale word"),
        ({"currency": "INR"}, "currency does not match"),
        ({"currency": None}, "without a currency"),
        ({"unit": "count", "currency": None}, "carries a currency"),
        ({"period": "recent years"}, "period has no year"),
        ({"period": "unknown"}, "period is missing"),
        ({"period": "2023-2025"}, "range of years"),
        ({"scope": "n/a"}, "scope is missing"),
    ],
)
def test_rejections(overrides: dict[str, Any], reason: str) -> None:
    with pytest.raises(FigureRejected, match=reason):
        validate_figure(fig(**overrides), PAGE)


def test_percent_needs_percent_sign_and_ranges_are_refused() -> None:
    with pytest.raises(FigureRejected, match="exactly one number"):
        validate_figure(fig(value_text="$29-$49"), "Plans cost $29-$49 per month in 2025.")
    with pytest.raises(FigureRejected, match="percent"):
        validate_figure(
            fig(
                value_text="32,000",
                unit="percent",
                currency=None,
                quote="There were 32,000 veterinary clinics in the United States in 2023.",
                period="2023",
            ),
            PAGE,
        )


def test_money_currency_may_come_from_the_quote() -> None:
    page = "Annual licences cost 1,200 US dollars per seat in 2025."
    result = validate_figure(
        fig(
            value_text="1,200",
            quote=page,
            scope="Annual licence price per seat",
            figure_type="price",
        ),
        page,
    )
    assert result.value == Decimal("1200")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2024", ("2024", date(2024, 1, 1), date(2024, 12, 31))),
        ("Q2 2025", ("2025Q2", date(2025, 4, 1), date(2025, 6, 30))),
        ("H2 2024", ("2024H2", date(2024, 7, 1), date(2024, 12, 31))),
        ("2026-03", ("2026-03", date(2026, 3, 1), date(2026, 3, 31))),
        ("March 2026", ("2026-03", date(2026, 3, 1), date(2026, 3, 31))),
        ("fiscal year 2023/2024", ("FY2023-24", date(2023, 4, 1), date(2024, 3, 31))),
    ],
)
def test_parse_period(text: str, expected: tuple[str, date, date]) -> None:
    assert parse_period(text) == expected


# --- Unit scale (published figures) ----------------------------------------------------------

DE_PAGE = (
    "Der deutsche Fahrradmarkt erreichte 2024 einen Umsatz von 5,16 Mrd. € laut Branchenverband.\n"
    "Der Markt lag bei 5,16 Mio. Euro im Jahr 2024.\n"
    "Der Umsatz betrug 5.160 Mio. € im Jahr 2024.\n"
    "Der Umsatz lag bei 2,1 Billionen Euro im Jahr 2024.\n"
    "Germany's bicycle market reached EUR 5.16 billion in 2024.\n"
    "A niche market was worth EUR 5.16 in 2024 per the survey.\n"
    "Revenue was EUR 5,160 in 2024 according to a small sample.\n"
)


def de_fig(**overrides: Any) -> ExtractedFigure:
    data: dict[str, Any] = {
        "value_text": "5,16 Mrd. €",
        "unit": "money",
        "currency": "EUR",
        "figure_type": "market_size",
        "scope": "German bicycle market",
        "period": "2024",
        "geography": "DE",
        "quote": "Der deutsche Fahrradmarkt erreichte 2024 einen Umsatz von 5,16 Mrd. € laut "
        "Branchenverband.",
    }
    data.update(overrides)
    return ExtractedFigure.model_validate(data)


def test_german_mrd_with_decimal_comma_is_scaled() -> None:
    assert validate_figure(de_fig(), DE_PAGE).value == Decimal("5160000000")


def test_german_mio_is_scaled() -> None:
    result = validate_figure(
        de_fig(
            value_text="5,16 Mio. Euro",
            quote="Der Markt lag bei 5,16 Mio. Euro im Jahr 2024.",
            figure_type="price",
        ),
        DE_PAGE,
    )
    assert result.value == Decimal("5160000")


def test_unscaled_value_when_quote_says_billion_is_refused() -> None:
    """The EUR 5.16K case: the scale word was dropped from value_text."""
    with pytest.raises(FigureRejected, match="scale word"):
        validate_figure(
            de_fig(
                value_text="EUR 5.16",
                quote="Germany's bicycle market reached EUR 5.16 billion in 2024.",
            ),
            DE_PAGE,
        )


def test_unscaled_value_when_quote_says_mrd_is_refused() -> None:
    with pytest.raises(FigureRejected, match="scale word"):
        validate_figure(de_fig(value_text="5,16"), DE_PAGE)


def test_scale_word_after_currency_is_not_dropped() -> None:
    page = "Der Markt erreichte 5,16 € Mrd. im Jahr 2024 laut Verband."
    with pytest.raises(FigureRejected, match="scale word"):
        validate_figure(de_fig(value_text="5,16", quote=page), page)


def test_ambiguous_billion_word_is_refused() -> None:
    with pytest.raises(FigureRejected, match="ambiguous"):
        validate_figure(
            de_fig(
                value_text="2,1 Billionen Euro",
                quote="Der Umsatz lag bei 2,1 Billionen Euro im Jahr 2024.",
            ),
            DE_PAGE,
        )


def test_ambiguous_thousands_group_with_foreign_scale_is_refused() -> None:
    with pytest.raises(FigureRejected, match="ambiguous"):
        validate_figure(
            de_fig(
                value_text="5.160 Mio. €",
                quote="Der Umsatz betrug 5.160 Mio. € im Jahr 2024.",
            ),
            DE_PAGE,
        )


def test_market_size_below_floor_is_refused() -> None:
    with pytest.raises(FigureRejected, match="implausibly small"):
        validate_figure(
            de_fig(
                value_text="EUR 5.16",
                quote="A niche market was worth EUR 5.16 in 2024 per the survey.",
            ),
            DE_PAGE,
        )
    with pytest.raises(FigureRejected, match="implausibly small"):
        validate_figure(
            de_fig(
                value_text="EUR 5,160",
                quote="Revenue was EUR 5,160 in 2024 according to a small sample.",
            ),
            DE_PAGE,
        )


def test_floor_applies_to_market_size_only() -> None:
    result = validate_figure(
        de_fig(
            value_text="EUR 5.16",
            figure_type="price",
            quote="A niche market was worth EUR 5.16 in 2024 per the survey.",
        ),
        DE_PAGE,
    )
    assert result.value == Decimal("5.16")


def test_english_billion_still_valid() -> None:
    result = validate_figure(
        de_fig(
            value_text="EUR 5.16 billion",
            quote="Germany's bicycle market reached EUR 5.16 billion in 2024.",
        ),
        DE_PAGE,
    )
    assert result.value == Decimal("5160000000")
