"""Published research: tier C/D by method_disclosed, the 3-year age rule, scope matching."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from apps.agent.llm.schemas import ExtractionResult
from apps.estimates.models import Estimate
from apps.evidence import published
from apps.evidence.pipeline import EvidenceRequest, gather_evidence
from apps.evidence.tests.conftest import MockWeb, extraction, figure
from apps.ledger.models import Fact, PublishedReport
from tests.factories import EstimateFactory

METHOD_TEXT = "Methodology: we surveyed 1,200 clinic owners and combined this with vendor data."


def _result(disclosed: bool) -> ExtractionResult:
    return ExtractionResult.model_validate(
        extraction(
            figure(),
            is_published_report=True,
            publisher="Example Consulting",
            report_title="Animal health outlook",
            method_disclosed=disclosed,
        )
    )


@pytest.mark.parametrize(
    ("disclosed", "page_text", "expected"),
    [
        (True, METHOD_TEXT, True),
        (True, "According to our research the market is growing.", False),  # claim only
        (False, METHOD_TEXT, False),
    ],
)
def test_method_disclosed_is_conservative(disclosed: bool, page_text: str, expected: bool) -> None:
    assert published.method_disclosed(_result(disclosed), page_text) is expected


@pytest.mark.parametrize(
    ("kwargs", "tier"),
    [
        ({"is_report": True, "disclosed": True}, "C"),
        ({"is_report": True, "disclosed": False}, "D"),
        # 3-year age rule vs. target year 2026: period 2022 is 4 years old → D
        ({"is_report": True, "disclosed": True, "period_end": date(2022, 12, 31)}, "D"),
        ({"is_report": True, "disclosed": True, "period_end": date(2023, 12, 31)}, "C"),
        # recent period but an old publication → D
        (
            {"is_report": True, "disclosed": True, "publication_date": date(2021, 6, 1)},
            "D",
        ),
        ({"is_report": False, "disclosed": False, "figure_type": "price"}, "C"),
        ({"is_report": False, "disclosed": False, "figure_type": "market_size"}, "D"),
    ],
)
def test_tier_rules(kwargs: dict[str, Any], tier: str) -> None:
    args: dict[str, Any] = {
        "figure_type": "market_size",
        "target_year": 2026,
        "period_end": date(2025, 12, 31),
        "publication_date": None,
        **kwargs,
    }
    assert published.tier_for(**args) == tier


@pytest.mark.parametrize(
    ("scope", "product", "match"),
    [
        (
            "US veterinary practice management software market",
            "veterinary practice-management software",
            "exact",
        ),
        ("Global veterinary software market", "veterinary practice-management software", "partial"),
        ("Pet food retail sales in Europe", "veterinary practice-management software", "none"),
    ],
)
def test_scope_match(scope: str, product: str, match: str) -> None:
    assert published.scope_match(scope, product) == match


REPORT_PAGE = """<!DOCTYPE html><html><head><title>Animal Health Outlook 2025</title>
<meta name="date" content="{published}"></head><body><article>
<h1>Animal Health Outlook 2025</h1>
<p>Example Consulting estimates that the US veterinary practice management software market was
worth USD 640 million in 2025.</p>
<p>{method}</p>
<p>The report covers clinics of all sizes across the United States and Canada.</p>
</article></body></html>"""

REPORT_FIGURE = figure(
    value_text="USD 640 million",
    figure_type="market_size",
    scope="US veterinary practice management software market",
    period="2025",
    quote="Example Consulting estimates that the US veterinary practice management software "
    "market was worth USD 640 million in 2025.",
)


def _run_report(
    fake_llm: Any, mock_web: MockWeb, *, method: str, disclosed: bool, published_on: str
) -> list[Fact]:
    url = "https://www.example-consulting.com/insights/animal-health-outlook"
    mock_web.add_page(url, REPORT_PAGE.format(method=method, published=published_on))
    fake_llm.add("evidence_queries.v1", {"queries": ["veterinary software market size US"]})
    fake_llm.add(
        "extract_figures.v3",
        extraction(
            REPORT_FIGURE,
            is_published_report=True,
            publisher="Example Consulting",
            report_title="Animal Health Outlook 2025",
            method_disclosed=disclosed,
        ),
    )
    estimate: Estimate = EstimateFactory.create(
        target_year=2026, spec={"product": "veterinary practice-management software"}
    )
    return gather_evidence(
        estimate=estimate,
        requests=[EvidenceRequest("veterinary software market size", ("market_size",), "US", 2025)],
        fetcher=mock_web.fetcher(),
    )


@pytest.mark.django_db
def test_report_with_disclosed_method_gives_tier_c(
    sources: None, fake_llm: Any, mock_web: MockWeb
) -> None:
    facts = _run_report(
        fake_llm, mock_web, method=METHOD_TEXT, disclosed=True, published_on="2025-09-15"
    )
    assert len(facts) == 1
    fact = facts[0]
    assert fact.tier == "C"
    assert fact.source.slug == "published_research"
    assert fact.report is not None
    report = PublishedReport.objects.get(pk=fact.report.pk)
    assert report.method_disclosed is True
    assert report.publisher == "Example Consulting"
    assert "exact" in report.method_notes  # scope match against the estimate's product
    assert published.scope_match_for_fact(fact, "veterinary practice-management software") == (
        "exact"
    )


@pytest.mark.django_db
def test_report_without_method_text_gives_tier_d(
    sources: None, fake_llm: Any, mock_web: MockWeb
) -> None:
    # The model claims a disclosed method, but the page has no methodology text.
    facts = _run_report(
        fake_llm,
        mock_web,
        method="Contact us to learn more about our research.",
        disclosed=True,
        published_on="2025-09-15",
    )
    assert [f.tier for f in facts] == ["D"]
    assert facts[0].report is not None and facts[0].report.method_disclosed is False


@pytest.mark.django_db
def test_report_published_more_than_three_years_before_target_is_tier_d(
    sources: None, fake_llm: Any, mock_web: MockWeb
) -> None:
    facts = _run_report(
        fake_llm, mock_web, method=METHOD_TEXT, disclosed=True, published_on="2021-03-01"
    )
    assert [f.tier for f in facts] == ["D"]
