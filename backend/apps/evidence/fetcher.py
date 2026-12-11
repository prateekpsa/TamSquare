"""Safe fetcher for web pages from search results, LLM output or users (security.md §6).

Every request goes through these checks, repeated for every redirect hop (at most 3):

1. Scheme `https`, port 443, no user-info in the URL, no numeric host in a non-canonical form
   (decimal `2130706433`, octal `0177.0.0.1`, hex `0x7f.1`, short `127.1`).
2. DNS is resolved here; the request is refused if ANY address is private, loopback,
   link-local, CGNAT, multicast, reserved, unspecified or a cloud metadata address (IPv4 and
   IPv6, including IPv4-mapped, NAT64 and 6to4 addresses that embed a blocked IPv4 address).
3. The TCP connection goes to the vetted IP (pinning): the network backend refuses any host it
   was not given a pin for, so DNS rebinding between the check and the connect cannot swap the
   target. TLS still verifies the certificate against the host name (SNI).
4. Limits: 10 s timeouts plus an overall deadline, 5 MB body (streamed, decoded size),
   content types html/pdf/plain only. No cookies, no credentials, no forwarded headers, a
   generic User-Agent, proxies from the environment ignored.
5. Polite per-domain pacing (2 s between requests to one domain) and robots.txt respected.

The SearXNG instance (settings.SEARXNG_BASE_URL, usually plain http on localhost) is the one
non-https exception, used only for search JSON (`searxng_get_json`), never for page fetches.
"""

from __future__ import annotations

import ipaddress
import json
import os
import socket
import ssl
import threading
import time
import urllib.robotparser
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx
from django.conf import settings

from core.logging import get_logger
from core.redaction import redact_url

log = get_logger(__name__)

MAX_REDIRECTS = 3
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_DEADLINE_SECONDS = 30.0
DEFAULT_DOMAIN_INTERVAL_SECONDS = 2.0
SEARCH_MAX_BYTES = 2 * 1024 * 1024

HTML_TYPES = frozenset({"text/html", "application/xhtml+xml"})
ALLOWED_CONTENT_TYPES = HTML_TYPES | {"application/pdf", "text/plain"}

_BLOCKED_NAMES = frozenset({"localhost", "metadata", "metadata.google.internal", "instance-data"})
_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain", ".home.arpa", ".lan")
_METADATA_IPS = frozenset(
    {
        ipaddress.ip_address("169.254.169.254"),
        ipaddress.ip_address("169.254.170.2"),
        ipaddress.ip_address("100.100.100.200"),
        ipaddress.ip_address("fd00:ec2::254"),
    }
)
_CGNAT = ipaddress.ip_network("100.64.0.0/10")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")

Resolver = Callable[[str], list[str]]
TransportFactory = Callable[[str, str], httpx.BaseTransport]


class FetchError(Exception):
    """A page could not be fetched safely. Messages never contain secrets."""


class BlockedURL(FetchError):
    """The URL or one of its addresses is not allowed (SSRF rules)."""


class HTTPStatusError(FetchError):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class ResponseTooLarge(FetchError):
    pass


class DisallowedContentType(FetchError):
    pass


class RobotsDisallowed(FetchError):
    pass


@dataclass(frozen=True)
class FetchedPage:
    url: str  # final URL after redirects
    status_code: int
    content_type: str
    charset: str | None
    content: bytes
    ip: str


# --- URL and address checks ------------------------------------------------------------------


def _is_numeric_label(label: str) -> bool:
    lowered = label.lower()
    if lowered.startswith("0x"):
        return all(c in "0123456789abcdef" for c in lowered[2:])
    return lowered.isdigit()


def check_url(url: str) -> str:
    """Static checks (scheme, port, user-info, host form). Returns the lower-case host."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise BlockedURL("malformed URL") from exc
    if parts.scheme.lower() != "https":
        raise BlockedURL("only https URLs may be fetched")
    if port not in (None, 443):
        raise BlockedURL("only port 443 may be fetched")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise BlockedURL("URLs with credentials are not allowed")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise BlockedURL("URL has no host")
    if host in _BLOCKED_NAMES or host.endswith(_BLOCKED_SUFFIXES):
        raise BlockedURL("internal host names are not allowed")
    if ":" in host:  # IPv6 literal
        try:
            vet_ip(host)
        except ValueError as exc:
            raise BlockedURL("invalid IPv6 literal") from exc
        return host
    labels = host.split(".")
    if all(_is_numeric_label(label) for label in labels if label):
        # Looks like an IPv4 literal: only the canonical dotted-quad form is accepted, so
        # decimal, octal, hex and shortened forms that resolvers expand cannot slip through.
        try:
            ipaddress.IPv4Address(host)
        except ValueError as exc:
            raise BlockedURL("non-canonical numeric host") from exc
        vet_ip(host)
    return host


def _blocked_reason(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str | None:
    if ip in _METADATA_IPS:
        return "cloud metadata address"
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = ip.ipv4_mapped or ip.sixtofour
        if embedded is None and ip in _NAT64:
            embedded = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if embedded is None and ip.teredo is not None:
            embedded = ip.teredo[1]
        if embedded is not None:
            inner = _blocked_reason(embedded)
            if inner:
                return f"embedded IPv4 {inner}"
    if isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT:
        return "carrier-grade NAT address"
    for attr in (
        "is_loopback",
        "is_private",
        "is_link_local",
        "is_multicast",
        "is_reserved",
        "is_unspecified",
    ):
        if getattr(ip, attr):
            return attr.removeprefix("is_").replace("_", "-") + " address"
    if isinstance(ip, ipaddress.IPv6Address) and ip.is_site_local:
        return "site-local address"
    if not ip.is_global:
        return "non-global address"
    return None


def vet_ip(address: str) -> str:
    """Raise BlockedURL unless `address` is a public unicast address. Returns it normalised."""
    ip = ipaddress.ip_address(address.split("%", 1)[0])  # drop an IPv6 zone id
    reason = _blocked_reason(ip)
    if reason:
        raise BlockedURL(f"address not allowed ({reason})")
    return str(ip)


def system_resolver(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise FetchError("DNS lookup failed") from exc
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def resolve_and_vet(host: str, resolver: Resolver) -> str:
    """Resolve and return the address to pin. Every resolved address must pass vet_ip."""
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        return vet_ip(str(literal))
    addresses = resolver(host)
    if not addresses:
        raise FetchError("DNS lookup returned no addresses")
    vetted = [vet_ip(a) for a in addresses]  # any blocked address refuses the whole host
    return vetted[0]


# --- Pinned connections ----------------------------------------------------------------------


class PinnedNetworkBackend(httpcore.NetworkBackend):
    """Connects only to pre-vetted IPs; any other host (or port) is refused."""

    def __init__(
        self, pins: Mapping[str, str], inner: httpcore.NetworkBackend | None = None
    ) -> None:
        self._pins = {host.lower(): ip for host, ip in pins.items()}
        self._inner = inner or httpcore.SyncBackend()

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.NetworkStream:
        ip = self._pins.get(host.rstrip(".").lower())
        if ip is None or port != 443:
            raise httpcore.ConnectError("connection target was not vetted")
        return self._inner.connect_tcp(
            ip, port, timeout=timeout, local_address=local_address, socket_options=socket_options
        )

    def connect_unix_socket(
        self, path: str, timeout: float | None = None, socket_options: Iterable[Any] | None = None
    ) -> httpcore.NetworkStream:
        raise httpcore.ConnectError("unix sockets are not allowed")

    def sleep(self, seconds: float) -> None:
        self._inner.sleep(seconds)


def _tls_context() -> ssl.SSLContext:
    """Certificate verification stays on. httpx's default (certifi only) is replaced by the
    bundle named in SSL_CERT_FILE when set, which is how a network that re-signs HTTPS with an
    organisation root (TLS inspection) is trusted; the process environment is otherwise ignored
    (trust_env=False: no proxies, no other environment settings)."""
    bundle = os.environ.get("SSL_CERT_FILE")
    if bundle and os.path.isfile(bundle):
        return ssl.create_default_context(cafile=bundle)
    return httpx.create_ssl_context(trust_env=False)


class PinnedTransport(httpx.HTTPTransport):
    """HTTP/1.1 transport whose connections go only to the pinned IP for each host."""

    def __init__(
        self, pins: Mapping[str, str], inner_backend: httpcore.NetworkBackend | None = None
    ) -> None:
        super().__init__(trust_env=False, retries=0)
        self._pool = httpcore.ConnectionPool(
            ssl_context=_tls_context(),
            max_connections=2,
            http1=True,
            http2=False,
            retries=0,
            network_backend=PinnedNetworkBackend(pins, inner_backend),
        )


def pinned_transport_factory(host: str, ip: str) -> httpx.BaseTransport:
    return PinnedTransport({host: ip})


# --- Per-domain pacing -----------------------------------------------------------------------


class DomainPacer:
    """At least `interval` seconds between requests to one domain.

    Uses the shared Redis token bucket when outbound rate limits are enabled, else (or if Redis
    is unreachable) an in-process clock.
    """

    def __init__(self, interval: float = DEFAULT_DOMAIN_INTERVAL_SECONDS) -> None:
        self.interval = interval
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, domain: str) -> None:
        if self.interval <= 0:
            return
        if getattr(settings, "OUTBOUND_RATE_LIMITS_ENABLED", False):
            try:
                from core.ratelimit import Limits, TokenBucketLimiter

                TokenBucketLimiter().acquire(
                    f"web:{domain}", Limits(per_second=Decimal(1) / Decimal(str(self.interval)))
                )
                return
            except Exception as exc:  # Redis down: fall back to local pacing
                log.warning("web_pacing_fallback", error=type(exc).__name__)
        with self._lock:
            now = time.monotonic()
            delay = self._last.get(domain, 0.0) + self.interval - now
            self._last[domain] = max(now, now + delay)
        if delay > 0:
            time.sleep(delay)


def _no_cookies() -> CookieJar:
    return CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))


def _parse_content_type(value: str) -> tuple[str, str | None]:
    main, _, rest = value.partition(";")
    charset = None
    for part in rest.split(";"):
        key, _, val = part.strip().partition("=")
        if key.lower() == "charset" and val:
            charset = val.strip("\"' ").lower()
    return main.strip().lower(), charset


# --- The fetcher -----------------------------------------------------------------------------


@dataclass
class SafeFetcher:
    resolver: Resolver = system_resolver
    transport_factory: TransportFactory = pinned_transport_factory
    max_bytes: int = field(
        default_factory=lambda: int(getattr(settings, "EVIDENCE_MAX_PAGE_BYTES", DEFAULT_MAX_BYTES))
    )
    timeout_seconds: float = field(
        default_factory=lambda: float(
            getattr(settings, "EVIDENCE_FETCH_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS)
        )
    )
    deadline_seconds: float = DEFAULT_DEADLINE_SECONDS
    respect_robots: bool = field(
        default_factory=lambda: bool(getattr(settings, "EVIDENCE_RESPECT_ROBOTS", True))
    )
    pacer: DomainPacer = field(
        default_factory=lambda: DomainPacer(
            float(
                getattr(
                    settings, "EVIDENCE_DOMAIN_INTERVAL_SECONDS", DEFAULT_DOMAIN_INTERVAL_SECONDS
                )
            )
        )
    )
    _robots: dict[str, urllib.robotparser.RobotFileParser | None] = field(
        default_factory=dict, repr=False
    )

    @property
    def user_agent(self) -> str:
        return str(getattr(settings, "OUTBOUND_USER_AGENT", "TamSquare/0.1"))

    def fetch(self, url: str) -> FetchedPage:
        if self.respect_robots:
            self._check_robots(url)
        return self._fetch(url, ALLOWED_CONTENT_TYPES)

    # Internals --------------------------------------------------------------------------

    def _fetch(self, url: str, allowed_types: frozenset[str] | set[str]) -> FetchedPage:
        current = url.split("#", 1)[0]
        deadline = time.monotonic() + self.deadline_seconds
        for _hop in range(MAX_REDIRECTS + 1):
            host = check_url(current)
            ip = resolve_and_vet(host, self.resolver)
            self.pacer.wait(host)
            try:
                result = self._request_once(current, host, ip, allowed_types, deadline)
            except httpx.HTTPError as exc:
                raise FetchError(f"transport error: {type(exc).__name__}") from None
            if isinstance(result, FetchedPage):
                return result
            current = result  # redirect target; checked again at the top of the loop
        raise FetchError(f"more than {MAX_REDIRECTS} redirects")

    def _request_once(
        self,
        url: str,
        host: str,
        ip: str,
        allowed_types: frozenset[str] | set[str],
        deadline: float,
    ) -> FetchedPage | str:
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/pdf,text/plain;q=0.9",
            "Accept-Encoding": "gzip, deflate",
        }
        client = httpx.Client(
            transport=self.transport_factory(host, ip),
            timeout=httpx.Timeout(self.timeout_seconds),
            follow_redirects=False,
            trust_env=False,
            cookies=_no_cookies(),
            headers=headers,
        )
        with client, client.stream("GET", url) as response:
            if response.is_redirect:
                location = response.headers.get("location", "")
                if not location:
                    raise FetchError("redirect without a Location header")
                return urljoin(url, location).split("#", 1)[0]
            if response.status_code != 200:
                raise HTTPStatusError(response.status_code)
            content_type, charset = _parse_content_type(response.headers.get("content-type", ""))
            if content_type not in allowed_types:
                raise DisallowedContentType(f"content type {content_type or 'missing'!r}")
            declared = response.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > self.max_bytes:
                raise ResponseTooLarge(f"body over {self.max_bytes} bytes")
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > self.max_bytes:
                    raise ResponseTooLarge(f"body over {self.max_bytes} bytes")
                if time.monotonic() > deadline:
                    raise FetchError("fetch deadline exceeded")
                chunks.append(chunk)
        log.info(
            "web_fetch",
            url=redact_url(url),
            status=200,
            bytes=size,
            content_type=content_type,
            cache_hit=False,
        )
        return FetchedPage(
            url=url,
            status_code=200,
            content_type=content_type,
            charset=charset,
            content=b"".join(chunks),
            ip=ip,
        )

    def _check_robots(self, url: str) -> None:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if host not in self._robots:
            self._robots[host] = self._load_robots(f"https://{host}/robots.txt")
        parser = self._robots[host]
        if parser is not None and not parser.can_fetch(self.user_agent.split("/")[0], url):
            raise RobotsDisallowed("robots.txt disallows this page")

    def _load_robots(self, robots_url: str) -> urllib.robotparser.RobotFileParser | None:
        """None means "no rules" (missing robots.txt). Unreachable (5xx) → disallow all."""
        parser = urllib.robotparser.RobotFileParser(robots_url)
        try:
            page = self._fetch(robots_url, {"text/plain", "text/html"})
        except HTTPStatusError as exc:
            if 400 <= exc.status_code < 500:
                return None  # no robots.txt: no rules (RFC 9309 §2.3.1.3)
            parser.disallow_all = True  # type: ignore[attr-defined]
            return parser
        except DisallowedContentType:
            return None
        except BlockedURL:
            raise
        except FetchError as exc:
            parser.disallow_all = True  # type: ignore[attr-defined]  # unreachable: disallow
            log.info("robots_unavailable", url=robots_url, error=type(exc).__name__)
            return parser
        parser.parse(page.content.decode("utf-8", errors="replace").splitlines())
        return parser


# --- SearXNG (the single configured local search host) ---------------------------------------


def searxng_get_json(
    params: Mapping[str, str], *, transport: httpx.BaseTransport | None = None
) -> Any:
    """GET {SEARXNG_BASE_URL}/search with format=json. Only that configured host is reachable."""
    base = str(getattr(settings, "SEARXNG_BASE_URL", "http://127.0.0.1:8888")).rstrip("/")
    parts = urlsplit(base)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise FetchError("SEARXNG_BASE_URL must be an http(s) URL")
    url = f"{base}/search"
    with (
        httpx.Client(
            transport=transport,
            timeout=httpx.Timeout(
                float(getattr(settings, "SEARXNG_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS))
            ),
            follow_redirects=False,
            trust_env=False,
            cookies=_no_cookies(),
            headers={"User-Agent": str(getattr(settings, "OUTBOUND_USER_AGENT", "TamSquare/0.1"))},
        ) as client,
        client.stream("GET", url, params={**params, "format": "json"}) as response,
    ):
        if response.status_code != 200:
            raise FetchError(f"search HTTP {response.status_code}")
        body = bytearray()
        for chunk in response.iter_bytes():
            body.extend(chunk)
            if len(body) > SEARCH_MAX_BYTES:
                raise ResponseTooLarge("search response too large")
    try:
        return json.loads(bytes(body))
    except ValueError as exc:
        raise FetchError("search response is not JSON") from exc
