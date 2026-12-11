"""Search result cache: hit/miss, TTL 0, failures not cached, no Tavily credit on a hit."""

from __future__ import annotations

from typing import Any

import pytest
from django.core.cache import cache

from apps.evidence import search


@pytest.fixture(autouse=True)
def _enabled(monkeypatch: pytest.MonkeyPatch, settings: Any) -> None:
    cache.clear()
    settings.SEARCH_CACHE_TTL_SECONDS = 3600
    settings.SEARCH_CACHE_BYPASS = False
    settings.TAVILY_MONTHLY_CREDIT_LIMIT = 100
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-placeholder")


def _result(url: str, engine: str = "searxng") -> search.SearchResult:
    return search.SearchResult(url, "title", "snippet", engine)


def test_searxng_hit_skips_the_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake(query: str, *, max_results: int = 10) -> list[search.SearchResult]:
        calls.append(query)
        return [_result("https://www.example.com/a")]

    monkeypatch.setattr(search, "searxng_search", fake)
    first = search.search(["Market  size of Vets"], confidentiality="internal")
    second = search.search(["market size of vets"], confidentiality="internal")  # normalised
    assert len(calls) == 1
    assert second == first
    search.search(["another query"], confidentiality="internal")
    assert len(calls) == 2


def test_params_are_part_of_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def fake(query: str, *, max_results: int = 10) -> list[search.SearchResult]:
        calls.append(max_results)
        return [_result("https://www.example.com/a")]

    monkeypatch.setattr(search, "searxng_search", fake)
    search.search(["q"], confidentiality="internal", max_results=5)
    search.search(["q"], confidentiality="internal", max_results=10)
    assert calls == [5, 10]


def test_ttl_zero_disables(monkeypatch: pytest.MonkeyPatch, settings: Any) -> None:
    settings.SEARCH_CACHE_TTL_SECONDS = 0
    calls: list[str] = []

    def fake(query: str, *, max_results: int = 10) -> list[search.SearchResult]:
        calls.append(query)
        return [_result("https://www.example.com/a")]

    monkeypatch.setattr(search, "searxng_search", fake)
    search.search(["q"], confidentiality="internal")
    search.search(["q"], confidentiality="internal")
    assert len(calls) == 2


def test_bypass_forces_fresh_results(monkeypatch: pytest.MonkeyPatch, settings: Any) -> None:
    calls: list[str] = []

    def fake(query: str, *, max_results: int = 10) -> list[search.SearchResult]:
        calls.append(query)
        return [_result("https://www.example.com/a")]

    monkeypatch.setattr(search, "searxng_search", fake)
    search.search(["q"], confidentiality="internal")
    settings.SEARCH_CACHE_BYPASS = True
    search.search(["q"], confidentiality="internal")
    assert len(calls) == 2


def test_tavily_hit_consumes_no_credit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(search, "searxng_search", lambda q, max_results=10: [])
    calls: list[str] = []

    def fake_tavily(query: str, *, max_results: int = 10) -> list[search.SearchResult]:
        calls.append(query)
        return [_result("https://www.example.com/t", "tavily")]

    monkeypatch.setattr(search, "tavily_search", fake_tavily)
    first = search.search(["q"], confidentiality="internal")
    assert search.tavily_credits_used() == 1
    second = search.search(["q"], confidentiality="internal")
    third = search.search(["Q "], confidentiality="internal")
    assert len(calls) == 1
    assert search.tavily_credits_used() == 1  # the hits cost nothing
    assert first == second == third


def test_cached_tavily_results_are_served_even_when_the_budget_is_spent(
    monkeypatch: pytest.MonkeyPatch, settings: Any
) -> None:
    monkeypatch.setattr(search, "searxng_search", lambda q, max_results=10: [])
    monkeypatch.setattr(
        search,
        "tavily_search",
        lambda q, max_results=10: [_result("https://www.example.com/t", "tavily")],
    )
    search.search(["q"], confidentiality="internal")
    settings.TAVILY_MONTHLY_CREDIT_LIMIT = 1  # now exhausted
    assert search.search(["q"], confidentiality="internal")  # still answered from the cache
    assert search.tavily_credits_used() == 1


def test_confidential_never_reads_a_cached_tavily_result(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(search, "searxng_search", lambda q, max_results=10: [])
    monkeypatch.setattr(
        search,
        "tavily_search",
        lambda q, max_results=10: [_result("https://www.example.com/t", "tavily")],
    )
    assert search.search(["q"], confidentiality="internal")
    assert search.search(["q"], confidentiality="confidential") == []


def test_empty_results_and_outages_are_not_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts: list[str] = []

    def down(query: str, *, max_results: int = 10) -> list[search.SearchResult]:
        attempts.append(query)
        raise search.SearchError("searxng: ReadTimeout")

    def tavily_down(query: str, *, max_results: int = 10) -> list[search.SearchResult]:
        raise search.SearchError("tavily: OutboundError")

    monkeypatch.setattr(search, "searxng_search", down)
    monkeypatch.setattr(search, "tavily_search", tavily_down)
    assert search.search(["q"], confidentiality="internal") == []
    assert search.search(["q"], confidentiality="internal") == []
    assert len(attempts) == 4  # two tries per call; nothing was cached from the failures

    # an empty answer is not cached either: the next call asks again
    monkeypatch.setattr(search, "searxng_search", lambda q, max_results=10: [])
    monkeypatch.setattr(search, "tavily_search", lambda q, max_results=10: [])
    search.search(["z"], confidentiality="internal")
    monkeypatch.setattr(
        search, "searxng_search", lambda q, max_results=10: [_result("https://www.example.com/z")]
    )
    assert search.search(["z"], confidentiality="internal")[0].url == "https://www.example.com/z"


def test_hit_is_marked_in_logs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        search, "searxng_search", lambda q, max_results=10: [_result("https://www.example.com/a")]
    )
    events: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(search.log, "info", lambda event, **kw: events.append((event, kw)))
    search.search(["q"], confidentiality="internal")
    assert not events
    search.search(["q"], confidentiality="internal")
    assert events[0][0] == "search_cache_hit" and events[0][1]["provider"] == "searxng"


def test_cache_outage_falls_back_to_live(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: Any, **kwargs: Any) -> Any:
        raise ConnectionError("redis down")

    monkeypatch.setattr(search.cache, "get", boom)
    monkeypatch.setattr(search.cache, "set", boom)
    monkeypatch.setattr(
        search, "searxng_search", lambda q, max_results=10: [_result("https://www.example.com/a")]
    )
    assert search.search(["q"], confidentiality="internal")
