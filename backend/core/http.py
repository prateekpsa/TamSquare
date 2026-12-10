"""Outbound HTTP for data-source connectors: host allow-list, retries, rate limits, redaction.

Only this module and `apps/evidence/fetcher.py` make outbound HTTP calls (file_structure.md §2).
Connector calls go to fixed, known API hosts; anything else is refused. URLs that come from
search results, LLM output or users go through the safe fetcher instead (security.md §6).
"""

from __future__ import annotations

import contextlib
import random
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from django.conf import settings

from core.logging import get_logger
from core.ratelimit import Limits, TokenBucketLimiter
from core.redaction import redact_url

log = get_logger(__name__)

RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_REDIRECTS = 3
DEFAULT_MAX_BYTES = 50 * 1024 * 1024


class OutboundError(Exception):
    """Raised for refused or failed outbound calls. Messages never contain secrets."""


class HostNotAllowed(OutboundError):
    pass


class ResponseTooLarge(OutboundError):
    pass


@dataclass
class OutboundResponse:
    status_code: int
    headers: Mapping[str, str]
    content: bytes
    url_redacted: str
    content_type: str

    def json(self) -> Any:
        import json

        return json.loads(self.content)

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


@dataclass
class SourceHttpClient:
    """HTTP client bound to one data source.

    `allowed_hosts` are exact host names; `limits` drive the shared Redis token bucket.
    """

    slug: str
    allowed_hosts: frozenset[str]
    limits: Limits = field(default_factory=Limits)
    timeout_seconds: float = 30.0
    max_attempts: int = 3
    max_bytes: int = DEFAULT_MAX_BYTES
    limiter: TokenBucketLimiter | None = None
    transport: httpx.BaseTransport | None = None

    def _check_url(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme != "https":
            raise HostNotAllowed(f"{self.slug}: only https is allowed")
        if parts.port not in (None, 443):
            raise HostNotAllowed(f"{self.slug}: only port 443 is allowed")
        host = (parts.hostname or "").lower()
        if host not in self.allowed_hosts:
            raise HostNotAllowed(f"{self.slug}: host {host!r} is not on the allow-list")

    def _client(self) -> httpx.Client:
        return httpx.Client(
            timeout=self.timeout_seconds,
            follow_redirects=False,
            headers={"User-Agent": settings.OUTBOUND_USER_AGENT, "Accept-Encoding": "gzip"},
            transport=self.transport,
        )

    def _limiter(self) -> TokenBucketLimiter | None:
        if not settings.OUTBOUND_RATE_LIMITS_ENABLED:
            return None
        if self.limiter is None:
            self.limiter = TokenBucketLimiter()
        return self.limiter

    def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | Iterable[tuple[str, Any]] | None = None,
        headers: Mapping[str, str] | None = None,
        json: Any = None,
    ) -> OutboundResponse:
        self._check_url(url)
        limiter = self._limiter()
        attempt = 0
        with self._client() as client:
            while True:
                attempt += 1
                if limiter is not None:
                    limiter.acquire(self.slug, self.limits)
                started = time.perf_counter()
                try:
                    response = self._send_following_redirects(
                        client, method, url, params=params, headers=headers, json=json
                    )
                except httpx.TransportError as exc:
                    log.warning(
                        "outbound_transport_error",
                        source=self.slug,
                        error=type(exc).__name__,
                        attempt=attempt,
                    )
                    if attempt >= self.max_attempts:
                        raise OutboundError(
                            f"{self.slug}: {type(exc).__name__} after {attempt} attempts"
                        ) from None
                    self._sleep_backoff(attempt, None)
                    continue
                latency_ms = round((time.perf_counter() - started) * 1000, 1)
                url_redacted = redact_url(str(response.url))
                log.info(
                    "outbound_request",
                    source=self.slug,
                    method=method,
                    url=url_redacted,
                    status=response.status_code,
                    latency_ms=latency_ms,
                    attempt=attempt,
                )
                if response.status_code in RETRY_STATUSES and attempt < self.max_attempts:
                    self._sleep_backoff(attempt, response.headers.get("Retry-After"))
                    continue
                content = response.content
                if len(content) > self.max_bytes:
                    raise ResponseTooLarge(f"{self.slug}: response over {self.max_bytes} bytes")
                return OutboundResponse(
                    status_code=response.status_code,
                    headers=dict(response.headers),
                    content=content,
                    url_redacted=url_redacted,
                    content_type=response.headers.get("content-type", "").split(";")[0].strip(),
                )

    def get(self, url: str, **kwargs: Any) -> OutboundResponse:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> OutboundResponse:
        return self.request("POST", url, **kwargs)

    def _send_following_redirects(
        self, client: httpx.Client, method: str, url: str, **kwargs: Any
    ) -> httpx.Response:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            response = client.request(method, current, **kwargs)
            if not response.is_redirect:
                return response
            location = response.headers.get("location", "")
            current = urljoin(str(response.url), location)
            self._check_url(current)  # every hop must stay on the allow-list
            kwargs.pop("params", None)  # the Location already carries its query
            if response.status_code in (301, 302, 303):
                method, kwargs = "GET", {k: v for k, v in kwargs.items() if k != "json"}
        raise OutboundError(f"{self.slug}: more than {MAX_REDIRECTS} redirects")

    @staticmethod
    def _sleep_backoff(attempt: int, retry_after: str | None) -> None:
        # Retry jitter, not security: a non-cryptographic generator is fine here.
        delay = min(2 ** (attempt - 1), 8) + random.uniform(0, 0.5)  # noqa: S311  # nosec B311
        if retry_after:
            try:
                delay = float(retry_after)
            except ValueError:
                with contextlib.suppress(TypeError, ValueError):
                    delay = max(0.0, parsedate_to_datetime(retry_after).timestamp() - time.time())
        time.sleep(min(delay, 30.0))
