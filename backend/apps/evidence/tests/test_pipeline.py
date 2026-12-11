"""gather_evidence end to end with fake_llm and a mocked web: one valid tier C fact."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from apps.estimates.models import Estimate
from apps.evidence import search
from apps.evidence.pipeline import EvidenceRequest, gather_evidence
from apps.evidence.tests.conftest import MockWeb, extraction, figure
from core.storage import get_storage
from tests.factories import EstimateFactory

PRICING_PAGE = """<!DOCTYPE html><html><head><title>VetSoft pricing</title></head><body>
<article><h1>Plans and pricing</h1>
<p>VetSoft is cloud practice-management software for small animal clinics in the United States.</p>
<p>The Standard plan costs $189 per month per clinic in 2026, billed annually.</p>
<p>Clinics with more than five veterinarians should contact sales for an enterprise quote.</p>
</article></body></html>"""


@pytest.mark.django_db
def test_gather_evidence_records_a_tier_c_quoted_fact(
    sources: None, fake_llm: Any, mock_web: MockWeb
) -> None:
    url = "https://www.vetsoft.example/pricing"
    mock_web.add_page(url, PRICING_PAGE)
    mock_web.add_page("https://www.example.com/report.pdf", b"%PDF-1.7", "application/pdf")
    fake_llm.add("evidence_queries.v1", {"queries": ["veterinary practice software pricing US"]})
    fake_llm.add("extract_figures.v2", extraction(figure()))
    estimate: Estimate = EstimateFactory.create(target_year=2026, confidentiality="internal")

    facts = gather_evidence(
        estimate=estimate,
        requests=[
            EvidenceRequest(
                topic="monthly subscription price of veterinary practice software",
                figure_types=("price",),
                geography="US",
                year=2026,
            )
        ],
        max_pages=6,
        fetcher=mock_web.fetcher(),
    )

    assert len(facts) == 1
    fact = facts[0]
    assert fact.value == Decimal("189")
    assert (fact.unit, fact.currency) == ("money", "USD")
    assert fact.tier == "C"
    assert fact.extraction_method == "quoted_text"
    assert fact.source.slug == "web_search"
    assert fact.report is None
    assert fact.quote is not None and "$189" in fact.quote
    assert fact.source_url == url
    assert (fact.period_label, fact.geography) == ("2026", "US")
    assert fact.snapshot is not None
    assert get_storage().get(fact.snapshot.storage_key).startswith(b"<!DOCTYPE html>")
    # The malformed PDF was skipped without failing the run; only the HTML reached
    # the model, and every call carried the estimate's confidentiality.
    extract_calls = [c for c in fake_llm.calls if c.prompt_id == "extract_figures.v2"]
    assert len(extract_calls) == 1
    assert {c.confidentiality for c in fake_llm.calls} == {"internal"}
    assert mock_web.queries == ["veterinary practice software pricing US"]

    # Idempotent: a second run records no duplicate.
    again = gather_evidence(
        estimate=estimate,
        requests=[EvidenceRequest("veterinary software price", ("price",), "US", 2026)],
        fetcher=mock_web.fetcher(),
    )
    assert [f.pk for f in again] == [fact.pk]


def test_confidential_estimates_never_use_tavily(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-placeholder")
    monkeypatch.setattr(search, "searxng_search", lambda q, max_results=10: [])
    called: list[str] = []

    def fake_tavily(query: str, *, max_results: int = 10) -> list[search.SearchResult]:
        called.append(query)
        return [search.SearchResult("https://www.example.com/a", "t", "s", "tavily")]

    monkeypatch.setattr(search, "tavily_search", fake_tavily)
    assert search.search(["q"], confidentiality="confidential") == []
    assert called == []
    results = search.search(["q"], confidentiality="internal")
    assert [r.url for r in results] == ["https://www.example.com/a"]


def test_tavily_stays_within_the_monthly_credit_limit(
    monkeypatch: pytest.MonkeyPatch, settings: Any
) -> None:
    from django.core.cache import cache

    cache.clear()
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-placeholder")
    settings.TAVILY_MONTHLY_CREDIT_LIMIT = 2
    monkeypatch.setattr(search, "searxng_search", lambda q, max_results=10: [])
    called: list[str] = []

    def fake_tavily(query: str, *, max_results: int = 10) -> list[search.SearchResult]:
        called.append(query)
        return [search.SearchResult(f"https://www.example.com/{query}", "t", "s", "tavily")]

    monkeypatch.setattr(search, "tavily_search", fake_tavily)
    search.search(["a", "b", "c", "d"], confidentiality="internal")
    assert called == ["a", "b"]
    assert search.tavily_credits_used() == 2


def test_searxng_timeout_is_retried_before_any_tavily_credit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from django.core.cache import cache

    cache.clear()
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-placeholder")
    attempts: list[str] = []

    def flaky(query: str, *, max_results: int = 10) -> list[search.SearchResult]:
        attempts.append(query)
        if len(attempts) == 1:
            raise search.SearchError("searxng: ReadTimeout")
        return [search.SearchResult("https://www.example.com/r", "t", "s", "searxng")]

    def no_tavily(query: str, *, max_results: int = 10) -> list[search.SearchResult]:
        raise AssertionError("Tavily must not be called when the retry succeeds")

    monkeypatch.setattr(search, "searxng_search", flaky)
    monkeypatch.setattr(search, "tavily_search", no_tavily)
    results = search.search(["q"], confidentiality="internal")
    assert [r.url for r in results] == ["https://www.example.com/r"]
    assert attempts == ["q", "q"] and search.tavily_credits_used() == 0


def test_video_and_social_pages_are_skipped() -> None:
    results = search.dedupe(
        [
            search.SearchResult("https://www.youtube.com/watch?v=x", "t", "s", "searxng"),
            search.SearchResult("https://m.facebook.com/p", "t", "s", "searxng"),
            search.SearchResult("https://box.com/report", "t", "s", "searxng"),
        ]
    )
    assert [r.url for r in results] == ["https://box.com/report"]


def test_search_results_are_https_only_and_deduplicated() -> None:
    results = search.dedupe(
        [
            search.SearchResult("https://www.Example.com/a/?utm_source=x#top", "t", "s", "searxng"),
            search.SearchResult("https://www.example.com/a", "t", "s", "searxng"),
            search.SearchResult("http://www.example.com/b", "t", "s", "searxng"),
            search.SearchResult("javascript:alert(1)", "t", "s", "searxng"),
        ]
    )
    assert [r.url for r in results] == ["https://www.example.com/a"]
