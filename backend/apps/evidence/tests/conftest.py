"""Helpers for evidence tests: a mocked web (search + pages) and a safe fetcher bound to it.

No test here touches the network: search is monkeypatched and pages are served by
httpx.MockTransport behind a fake DNS resolver that returns a public address.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest

from apps.evidence import fetcher as fetcher_mod
from apps.evidence import search as search_mod

PUBLIC_IP = "93.184.216.34"
FIXTURES = Path(__file__).parent / "fixtures"


@dataclass
class MockWeb:
    pages: dict[str, tuple[str, bytes]] = field(default_factory=dict)  # url → (type, body)
    results: list[str] = field(default_factory=list)  # URLs returned by search
    requests: list[httpx.Request] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)

    def add_page(self, url: str, body: str | bytes, content_type: str = "text/html") -> None:
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.pages[url] = (content_type, data)
        self.results.append(url)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        if url in self.pages:
            content_type, body = self.pages[url]
            return httpx.Response(200, headers={"content-type": content_type}, content=body)
        return httpx.Response(404, headers={"content-type": "text/plain"}, content=b"not found")

    def fetcher(self) -> fetcher_mod.SafeFetcher:
        transport = httpx.MockTransport(self.handler)
        return fetcher_mod.SafeFetcher(
            resolver=lambda host: [PUBLIC_IP],
            transport_factory=lambda host, ip: transport,
            pacer=fetcher_mod.DomainPacer(0),
            respect_robots=True,
        )


@pytest.fixture
def mock_web(monkeypatch: pytest.MonkeyPatch) -> MockWeb:
    web = MockWeb()

    def fake_searxng(query: str, *, max_results: int = 10) -> list[search_mod.SearchResult]:
        web.queries.append(query)
        return [
            search_mod.SearchResult(url=u, title="t", snippet="s", engine="searxng")
            for u in web.results[:max_results]
        ]

    def no_tavily(query: str, *, max_results: int = 10) -> list[search_mod.SearchResult]:
        raise AssertionError("Tavily must not be called in tests")

    monkeypatch.setattr(search_mod, "searxng_search", fake_searxng)
    monkeypatch.setattr(search_mod, "tavily_search", no_tavily)
    return web


def figure(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "value_text": "$189",
        "unit": "money",
        "currency": "USD",
        "figure_type": "price",
        "scope": "VetSoft Standard plan price per clinic per month (US)",
        "period": "2026",
        "geography": "US",
        "quote": "The Standard plan costs $189 per month per clinic in 2026, billed annually.",
        "page_ref": None,
    }
    base.update(overrides)
    return base


def extraction(*figures: dict[str, Any], **report: Any) -> dict[str, Any]:
    return {"figures": list(figures), **report}


ReplyFn = Callable[[dict[str, Any]], dict[str, Any]]
