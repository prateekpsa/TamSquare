"""Web search: self-hosted SearXNG first, Tavily as a fallback (architecture.md §4.5).

Confidential estimates use SearXNG only: their queries never go to a hosted search API.
Results are https only, de-duplicated by canonical URL, without video and social pages (no
figures to quote; each would waste a page slot and an LLM call). Snippets are untrusted text.

Tavily credits are scarce (free plan: 1,000 a month). It is called only when SearXNG, tried
twice, has no result for a query, and never beyond TAVILY_MONTHLY_CREDIT_LIMIT calls in a
calendar month (counted in the shared cache).
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.evidence import fetcher
from core.logging import get_logger

log = get_logger(__name__)

TAVILY_URL = "https://api.tavily.com/search"
_TRACKING_PARAMS = ("utm_", "gclid", "fbclid", "mc_cid", "mc_eid", "ref_src")
# Hosts whose pages have no quotable figures in their text.
SKIP_HOSTS = (
    "youtube.com",
    "youtu.be",
    "vimeo.com",
    "tiktok.com",
    "instagram.com",
    "facebook.com",
    "x.com",
    "twitter.com",
    "pinterest.com",
)


def _skipped_host(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in SKIP_HOSTS)


class SearchError(Exception):
    pass


@dataclass(frozen=True)
class SearchResult:
    url: str
    title: str
    snippet: str
    engine: str  # "searxng" or "tavily"


def canonical_url(url: str) -> str | None:
    """https URL without fragment and tracking parameters; None if not https or malformed."""
    try:
        parts = urlsplit(url.strip())
        parts.port  # noqa: B018 - raises ValueError on a malformed port
    except ValueError:
        return None
    if parts.scheme.lower() != "https" or not parts.hostname:
        return None
    query = urlencode(
        [
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not k.lower().startswith(_TRACKING_PARAMS)
        ]
    )
    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/")
    return urlunsplit(("https", parts.netloc.lower(), path, query, ""))


def dedupe(results: Iterable[SearchResult]) -> list[SearchResult]:
    seen: set[str] = set()
    out: list[SearchResult] = []
    for result in results:
        url = canonical_url(result.url)
        if url is None or url in seen or _skipped_host(url):
            continue
        seen.add(url)
        out.append(
            SearchResult(
                url=url,
                title=result.title[:500],
                snippet=result.snippet[:1000],
                engine=result.engine,
            )
        )
    return out


def searxng_search(query: str, *, max_results: int = 10) -> list[SearchResult]:
    params = {"q": query, "safesearch": "1", "language": "en"}
    try:
        payload = fetcher.searxng_get_json(params)
    except (fetcher.FetchError, httpx.HTTPError) as exc:
        raise SearchError(f"searxng: {type(exc).__name__}") from None
    items = payload.get("results", []) if isinstance(payload, dict) else []
    results = [
        SearchResult(
            url=str(item.get("url", "")),
            title=str(item.get("title", "")),
            snippet=str(item.get("content", "")),
            engine="searxng",
        )
        for item in items
        if isinstance(item, dict)
    ]
    return results[:max_results]


def tavily_search(query: str, *, max_results: int = 10) -> list[SearchResult]:
    """Hosted fallback. Uses the allow-listed connector client (core/http.py)."""
    from core.http import OutboundError, SourceHttpClient

    key = os.environ.get("TAVILY_API_KEY") or getattr(settings, "TAVILY_API_KEY", "")
    if not key:
        return []
    client = SourceHttpClient(slug="tavily", allowed_hosts=frozenset({"api.tavily.com"}))
    try:
        response = client.post(
            TAVILY_URL,
            json={"query": query, "max_results": max_results, "search_depth": "basic"},
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        payload = response.json() if response.status_code == 200 else {}
    except (OutboundError, ValueError) as exc:
        raise SearchError(f"tavily: {type(exc).__name__}") from None
    items = payload.get("results", []) if isinstance(payload, dict) else []
    return [
        SearchResult(
            url=str(item.get("url", "")),
            title=str(item.get("title", "")),
            snippet=str(item.get("content", "")),
            engine="tavily",
        )
        for item in items
        if isinstance(item, dict)
    ][:max_results]


def tavily_allowed(confidentiality: str) -> bool:
    has_key = bool(os.environ.get("TAVILY_API_KEY") or getattr(settings, "TAVILY_API_KEY", ""))
    return has_key and confidentiality != "confidential"


def _budget_key() -> str:
    return f"tavily:credits:{timezone.now():%Y-%m}"


def tavily_credits_used() -> int:
    return int(cache.get(_budget_key(), 0))


def _take_tavily_credit() -> bool:
    """Count one credit against this month's limit; False (and nothing counted) when spent."""
    limit = int(getattr(settings, "TAVILY_MONTHLY_CREDIT_LIMIT", 900))
    key = _budget_key()
    cache.add(key, 0, timeout=40 * 24 * 3600)
    used = cache.incr(key)
    if used > limit:
        cache.decr(key)
        log.warning("tavily_budget_exhausted", limit=limit)
        return False
    return True


def _searxng_with_retry(query: str, max_results: int) -> list[SearchResult]:
    """SearXNG, retried once after an error (a timeout must not cost a Tavily credit)."""
    for attempt in (1, 2):
        try:
            return searxng_search(query, max_results=max_results)
        except SearchError as exc:
            log.warning("search_failed", engine="searxng", error=str(exc), attempt=attempt)
    return []


def search(
    queries: Iterable[str], *, confidentiality: str, max_results: int = 10
) -> list[SearchResult]:
    """Run each query on SearXNG; fall back to Tavily per query when allowed and needed."""
    collected: list[SearchResult] = []
    for query in queries:
        query = query.strip()[:300]
        if not query:
            continue
        results = _searxng_with_retry(query, max_results)
        if not dedupe(results) and tavily_allowed(confidentiality) and _take_tavily_credit():
            try:
                results = tavily_search(query, max_results=max_results)
            except SearchError as exc:
                log.warning("search_failed", engine="tavily", error=str(exc))
        collected.extend(results)
    return dedupe(collected)
