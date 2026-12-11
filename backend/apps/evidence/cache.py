"""Cache of fetched pages, so re-running a question reads the same page text.

The same switch and confidentiality rule govern the search-result cache (search.py): nothing
is read or stored when EVIDENCE_CACHE_ENABLED is false, and confidential estimates never use
the cache. Keys are a hash of the canonical URL; values are the page bytes and headers (public
web content, no credentials, never logged). Only successful fetches are stored.
"""

from __future__ import annotations

import hashlib
from typing import Any

from django.conf import settings
from django.core.cache import cache

from apps.evidence.fetcher import FetchedPage
from core.logging import get_logger

log = get_logger(__name__)

# Pages above this size are not cached (they would crowd the cache for one run's benefit).
MAX_CACHED_PAGE_BYTES = 8 * 1024 * 1024


def evidence_cache_enabled() -> bool:
    return bool(getattr(settings, "EVIDENCE_CACHE_ENABLED", False))


def cache_allowed(confidentiality: str) -> bool:
    """False for confidential estimates and when the master switch is off."""
    return confidentiality != "confidential" and evidence_cache_enabled()


def page_ttl() -> int:
    return max(0, int(getattr(settings, "EVIDENCE_CACHE_TTL_SECONDS", 0)))


def _page_key(url: str) -> str:
    return f"evidence:page:v1:{hashlib.sha256(url.split('#', 1)[0].encode()).hexdigest()}"


def get_page(url: str, confidentiality: str) -> FetchedPage | None:
    if not cache_allowed(confidentiality) or page_ttl() <= 0:
        return None
    try:
        stored: Any = cache.get(_page_key(url))
        if not isinstance(stored, dict):
            return None
        return FetchedPage(
            url=str(stored["url"]),
            status_code=int(stored["status_code"]),
            content_type=str(stored["content_type"]),
            charset=stored["charset"],
            content=bytes(stored["content"]),
            ip=str(stored["ip"]),
        )
    except Exception as exc:  # cache outage or a malformed entry is a miss
        log.warning("evidence_cache_error", op="get", error=type(exc).__name__)
        return None


def put_page(url: str, page: FetchedPage, confidentiality: str) -> None:
    ttl = page_ttl()
    if not cache_allowed(confidentiality) or ttl <= 0:
        return
    if page.status_code != 200 or len(page.content) > MAX_CACHED_PAGE_BYTES:
        return
    try:
        cache.set(
            _page_key(url),
            {
                "url": page.url,
                "status_code": page.status_code,
                "content_type": page.content_type,
                "charset": page.charset,
                "content": page.content,
                "ip": page.ip,
            },
            timeout=ttl,
        )
    except Exception as exc:
        log.warning("evidence_cache_error", op="set", error=type(exc).__name__)
