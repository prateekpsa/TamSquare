"""Outbound HTTP for data-source connectors: host allow-list, retries, rate limits, redaction.

Only this module and `apps/evidence/fetcher.py` make outbound HTTP calls (file_structure.md §2).
Connector calls go to fixed, known API hosts; anything else is refused. URLs that come from
search results, LLM output or users go through the safe fetcher instead (security.md §6).
"""

from __future__ import annotations

import contextlib
import hashlib
import json as jsonlib
import random
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from django.conf import settings
from django.core.cache import cache

from core.logging import get_logger
from core.ratelimit import Limits, TokenBucketLimiter
from core.redaction import (
    is_secret_name,
    redact_bytes,
    redact_headers,
    redact_text,
    redact_url,
    scrub_mapping,
)

log = get_logger(__name__)

RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_REDIRECTS = 3
DEFAULT_MAX_BYTES = 50 * 1024 * 1024
# Response cache (opt-in per client, see SourceHttpClient.cache_responses).
RESPONSE_CACHE_MAX_BYTES = 20 * 1024 * 1024
# Request headers that can change the response body; every other header is left out of the
# cache key (it may carry credentials under a name the redaction does not know).
_CACHE_KEY_HEADERS = ("accept", "accept-language", "content-type")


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
    # Opt-in response cache for official APIs: only successful (2xx) responses are stored, for
    # SOURCE_RESPONSE_CACHE_TTL_SECONDS, keyed by the request with credentials removed.
    cache_responses: bool = False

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
        bypass_cache: bool = False,
    ) -> OutboundResponse:
        self._check_url(url)  # SSRF and allow-list checks come before any cache lookup
        ttl = self._cache_ttl()
        if ttl <= 0:
            return self._request_live(method, url, params=params, headers=headers, json=json)
        cache_key = self._cache_key(method, url, params, headers, json)
        refresh = bypass_cache or bool(getattr(settings, "SOURCE_RESPONSE_CACHE_BYPASS", False))
        if not refresh:
            hit = self._cache_read(cache_key)
            if hit is not None:
                log.info(
                    "outbound_cache_hit", source=self.slug, method=method, url=hit.url_redacted
                )
                return hit
        response = self._request_live(method, url, params=params, headers=headers, json=json)
        if 200 <= response.status_code < 300:
            secrets = self._secret_values(params, headers, json)
            self._cache_write(cache_key, response, secrets, ttl)
        return response

    # --- response cache -------------------------------------------------------------------
    def _cache_ttl(self) -> int:
        if not self.cache_responses:
            return 0
        return max(0, int(getattr(settings, "SOURCE_RESPONSE_CACHE_TTL_SECONDS", 0)))

    @staticmethod
    def _param_items(
        params: Mapping[str, Any] | Iterable[tuple[str, Any]] | None,
    ) -> list[tuple[str, Any]]:
        if params is None:
            return []
        items = params.items() if isinstance(params, Mapping) else params
        return [(str(k), v) for k, v in items]

    def _secret_values(
        self,
        params: Mapping[str, Any] | Iterable[tuple[str, Any]] | None,
        headers: Mapping[str, str] | None,
        json: Any,
    ) -> list[str]:
        values = [str(v) for k, v in self._param_items(params) if is_secret_name(k) and v]
        values += [str(v) for k, v in (headers or {}).items() if is_secret_name(k) and v]
        if isinstance(json, Mapping):
            values += [str(v) for k, v in json.items() if is_secret_name(str(k)) and v]
        return values

    def _cache_key(
        self,
        method: str,
        url: str,
        params: Mapping[str, Any] | Iterable[tuple[str, Any]] | None,
        headers: Mapping[str, str] | None,
        json: Any,
    ) -> str:
        """Hash of the request with credentials removed (same redaction as the snapshots)."""
        safe_params = [
            (k, "[REDACTED]" if is_secret_name(k) else v) for k, v in self._param_items(params)
        ]
        safe_headers = {
            k.lower(): v
            for k, v in redact_headers(headers or {}).items()
            if k.lower() in _CACHE_KEY_HEADERS
        }
        material = jsonlib.dumps(
            [
                method.upper(),
                redact_url(url),
                sorted(safe_params, key=lambda kv: (kv[0], str(kv[1]))),
                sorted(safe_headers.items()),
                scrub_mapping(json),
            ],
            sort_keys=True,
            default=str,
        )
        digest = hashlib.sha256(redact_text(material).encode()).hexdigest()
        return f"outbound:resp:v1:{self.slug}:{digest}"

    @staticmethod
    def _cache_read(key: str) -> OutboundResponse | None:
        try:
            stored = cache.get(key)
        except Exception as exc:
            log.warning("outbound_cache_error", op="get", error=type(exc).__name__)
            return None
        if not isinstance(stored, dict):
            return None
        try:
            return OutboundResponse(
                status_code=int(stored["status_code"]),
                headers=dict(stored["headers"]),
                content=bytes(stored["content"]),
                url_redacted=str(stored["url_redacted"]),
                content_type=str(stored["content_type"]),
            )
        except (KeyError, TypeError, ValueError):
            return None

    def _cache_write(
        self, key: str, response: OutboundResponse, secrets: list[str], ttl: int
    ) -> None:
        if len(response.content) > RESPONSE_CACHE_MAX_BYTES:
            return
        value = {
            "status_code": response.status_code,
            "headers": redact_headers(dict(response.headers)),
            # Some APIs (BEA) echo the key in the body; the stored copy never holds it.
            "content": redact_bytes(response.content, secrets),
            "url_redacted": response.url_redacted,
            "content_type": response.content_type,
        }
        try:
            cache.set(key, value, timeout=ttl)
        except Exception as exc:
            log.warning("outbound_cache_error", op="set", error=type(exc).__name__)

    def _request_live(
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
