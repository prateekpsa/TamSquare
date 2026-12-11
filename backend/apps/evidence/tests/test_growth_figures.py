"""Growth rates (CAGR) and base/forecast sizes of a market report become facts the calculation
can use to bring a published figure to the target year."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from apps.agent.llm.schemas import ExtractedFigure
from apps.estimates.models import Estimate
from apps.evidence import validate
from apps.evidence.pipeline import EvidenceRequest, gather_evidence
from apps.evidence.tests.conftest import MockWeb, extraction, figure
from tests.factories import EstimateFactory

PAGE = """<!DOCTYPE html><html><head><title>Veterinary software market</title>
<meta name="date" content="2025-09-15"></head><body><article>
<h1>US veterinary software market</h1>
<p>The US veterinary software market was valued at USD 420 million in 2024.</p>
<p>The US veterinary software market is expected to reach USD 586.4 million by 2030.</p>
<p>The market is projected to grow at a CAGR of 5.8% from 2025 to 2030.</p>
<p>Methodology: we surveyed 900 clinics and combined this with vendor revenue data.</p>
</article></body></html>"""

BASE = figure(
    value_text="USD 420 million", figure_type="market_size", period="2024",
    scope="US veterinary software market",
    quote="The US veterinary software market was valued at USD 420 million in 2024.",
)  # fmt: skip
FORECAST = figure(
    value_text="USD 586.4 million", figure_type="market_size", period="2030",
    scope="US veterinary software market",
    quote="The US veterinary software market is expected to reach USD 586.4 million by 2030.",
)  # fmt: skip
CAGR = figure(
    value_text="5.8%", unit="percent", currency=None, figure_type="growth_rate",
    scope="US veterinary software market", period="2025 to 2030",
    quote="The market is projected to grow at a CAGR of 5.8% from 2025 to 2030.",
)  # fmt: skip


def _validated(raw: dict[str, Any], text: str = PAGE) -> validate.ValidatedFigure:
    return validate.validate_figure(ExtractedFigure.model_validate(raw), text)


def test_growth_rate_period_may_span_years() -> None:
    result = _validated(CAGR)
    assert result.value == Decimal("5.8")
    assert result.period_label == "2025-2030"
    assert (result.period_start, result.period_end) == (date(2025, 1, 1), date(2030, 12, 31))


@pytest.mark.parametrize("text", ["2025-2030", "2025 – 2030", "2025-30", "2025 through 2030"])
def test_growth_period_spellings(text: str) -> None:
    label, start, end = validate.parse_growth_period(text)
    assert (label, start.year, end.year) == ("2025-2030", 2025, 2030)


def test_other_figures_still_reject_a_year_range() -> None:
    with pytest.raises(validate.FigureRejected, match="range"):
        _validated({**BASE, "period": "2024-2030"})


@pytest.mark.parametrize(
    "quote",
    [
        "The market is projected to decline at a CAGR of 5.8% from 2025 to 2030.",
        "Sales will shrink by 5.8% a year (CAGR) from 2025 to 2030.",
    ],
)
def test_a_falling_market_is_not_stored_as_growth(quote: str) -> None:
    with pytest.raises(validate.FigureRejected, match=r"decline|negative"):
        _validated({**CAGR, "quote": quote}, quote)


def test_negative_sign_is_rejected() -> None:
    quote = "The CAGR is -5.8% from 2025 to 2030."
    with pytest.raises(validate.FigureRejected, match="negative"):
        _validated({**CAGR, "value_text": "-5.8%", "quote": quote}, quote)


@pytest.mark.django_db
def test_gather_evidence_keeps_base_forecast_and_cagr(
    sources: None, fake_llm: Any, mock_web: MockWeb
) -> None:
    url = "https://www.example-consulting.com/vet-software"
    mock_web.add_page(url, PAGE)
    fake_llm.add("evidence_queries.v1", {"queries": ["veterinary software market size US"]})
    fake_llm.add(
        "extract_figures.v3",
        extraction(
            BASE, FORECAST, {**CAGR, "scope": "the segment"},
            is_published_report=True, publisher="Example Consulting",
            report_title="US veterinary software market", method_disclosed=True,
        ),
    )  # fmt: skip
    estimate: Estimate = EstimateFactory.create(target_year=2026)

    facts = gather_evidence(
        estimate=estimate,
        requests=[
            EvidenceRequest(
                "market size of veterinary software", ("market_size", "growth_rate"), "US", 2026
            )
        ],
        fetcher=mock_web.fetcher(),
    )

    by_period = {f.period_label: f for f in facts}
    assert set(by_period) == {"2024", "2030", "2025-2030"}
    assert by_period["2024"].value == Decimal("420000000")
    growth = by_period["2025-2030"]
    assert (growth.unit, growth.value) == ("percent", Decimal("5.8"))
    # A growth rate is always labelled as one, even if the model's scope does not say so.
    assert growth.label.startswith("Growth rate (CAGR):")
    assert growth.series_id == by_period["2030"].series_id  # same report
    # period 2030 is 4 years past 2026 but within the 3-year-old rule: tier C (method disclosed)
    assert {f.tier for f in facts} == {"C"}
