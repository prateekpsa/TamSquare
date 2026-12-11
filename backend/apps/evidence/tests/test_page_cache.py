"""Page cache and the evidence-cache switch: hit/miss, confidential never cached, switch off."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from django.core.cache import cache

from apps.evidence import cache as page_cache
from apps.evidence import search
from apps.evidence.pipeline import EvidenceRequest, gather_evidence
from apps.evidence.tests.conftest import MockWeb, extraction, figure
from apps.evidence.tests.test_pipeline import PRICING_PAGE
from tests.factories import EstimateFactory

URL = "https://www.vetsoft.example/pricing"


@pytest.fixture(autouse=True)
def _enabled(settings: Any) -> Iterator[None]:
    cache.clear()
    settings.EVIDENCE_CACHE_ENABLED = True
    settings.EVIDENCE_CACHE_TTL_SECONDS = 3600
    settings.SEARCH_CACHE_TTL_SECONDS = 3600
    yield
    cache.clear()


def _page_requests(web: MockWeb) -> int:
    return len([r for r in web.requests if str(r.url) == URL])


def _run(web: MockWeb, fake_llm: Any, confidentiality: str = "internal") -> int:
    fake_llm.add("evidence_queries.v1", {"queries": ["veterinary software pricing"]})
    fake_llm.add("extract_figures.v3", extraction(figure()))
    estimate = EstimateFactory.create(target_year=2026, confidentiality=confidentiality)
    facts = gather_evidence(
        estimate=estimate,
        requests=[EvidenceRequest("price of veterinary software", ("price",), "US", 2026)],
        fetcher=web.fetcher(),
    )
    return len(facts)


@pytest.mark.django_db
def test_second_run_reads_the_page_and_the_search_from_the_cache(
    sources: None, fake_llm: Any, mock_web: MockWeb
) -> None:
    mock_web.add_page(URL, PRICING_PAGE)
    assert _run(mock_web, fake_llm) == 1
    assert _run(mock_web, fake_llm) == 1
    assert _page_requests(mock_web) == 1  # the second run did not fetch the page again
    assert len(mock_web.queries) == 1  # nor search again


@pytest.mark.django_db
def test_confidential_estimate_never_uses_the_cache(
    sources: None, fake_llm: Any, mock_web: MockWeb
) -> None:
    mock_web.add_page(URL, PRICING_PAGE)
    _run(mock_web, fake_llm, "confidential")
    _run(mock_web, fake_llm, "confidential")
    assert _page_requests(mock_web) == 2
    assert len(mock_web.queries) == 2
    # and nothing was left behind for others to read
    assert page_cache.get_page(URL, "internal") is None
    assert not cache._cache  # type: ignore[attr-defined]


@pytest.mark.django_db
def test_switch_off_skips_reads_and_writes(
    sources: None, fake_llm: Any, mock_web: MockWeb, settings: Any
) -> None:
    mock_web.add_page(URL, PRICING_PAGE)
    settings.EVIDENCE_CACHE_ENABLED = False
    _run(mock_web, fake_llm)
    _run(mock_web, fake_llm)
    assert _page_requests(mock_web) == 2
    assert len(mock_web.queries) == 2
    settings.EVIDENCE_CACHE_ENABLED = True
    assert page_cache.get_page(URL, "internal") is None  # nothing was stored while off


def test_failed_fetches_are_not_cached() -> None:
    from apps.evidence.fetcher import FetchedPage

    bad = FetchedPage(URL, 404, "text/plain", None, b"nope", "1.2.3.4")
    page_cache.put_page(URL, bad, "internal")
    assert page_cache.get_page(URL, "internal") is None
    good = FetchedPage(URL, 200, "text/html", "utf-8", b"<p>hi</p>", "1.2.3.4")
    page_cache.put_page(URL, good, "internal")
    assert page_cache.get_page(URL, "internal") == good
    assert page_cache.get_page(URL + "#frag", "internal") == good  # fragments are not part of it
    assert page_cache.get_page("https://other.example/x", "internal") is None


def test_search_cache_follows_the_switch_and_confidentiality(
    monkeypatch: pytest.MonkeyPatch, settings: Any
) -> None:
    calls: list[str] = []

    def fake(query: str, *, max_results: int = 10) -> list[search.SearchResult]:
        calls.append(query)
        return [search.SearchResult("https://www.example.com/a", "t", "s", "searxng")]

    monkeypatch.setattr(search, "searxng_search", fake)
    search.search(["q"], confidentiality="confidential")
    search.search(["q"], confidentiality="confidential")
    assert len(calls) == 2
    search.search(["q"], confidentiality="internal")
    search.search(["q"], confidentiality="internal")
    assert len(calls) == 3
    settings.EVIDENCE_CACHE_ENABLED = False
    search.search(["q"], confidentiality="internal")
    assert len(calls) == 4
