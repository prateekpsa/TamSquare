"""SSRF suite for the safe fetcher (security.md §6). No real network: MockTransport + fake DNS."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import httpcore
import httpx
import pytest

from apps.evidence import fetcher as f

PUBLIC_IP = "93.184.216.34"
HTML = {"content-type": "text/html; charset=utf-8"}


def make_fetcher(
    handler: Callable[[httpx.Request], httpx.Response],
    resolver: Callable[[str], list[str]] | None = None,
    **kwargs: Any,
) -> tuple[f.SafeFetcher, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def recording(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    transport = httpx.MockTransport(recording)
    fetcher = f.SafeFetcher(
        resolver=resolver or (lambda host: [PUBLIC_IP]),
        transport_factory=lambda host, ip: transport,
        respect_robots=False,
        pacer=f.DomainPacer(0),
        **kwargs,
    )
    return fetcher, seen


def ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, headers=HTML, content=b"<html><body>ok</body></html>")


BLOCKED_URLS = [
    # scheme, port, credentials
    "http://example.com/",
    "ftp://example.com/file",
    "https://example.com:8443/",
    "https://example.com:80/",
    "https://user:secret@example.com/",
    # loopback, private, link-local, metadata, CGNAT, multicast, reserved, unspecified
    "https://localhost/",
    "https://app.localhost/",
    "https://metadata.google.internal/computeMetadata/v1/",
    "https://127.0.0.1/",
    "https://10.0.0.1/",
    "https://172.16.5.4/",
    "https://192.168.1.1/",
    "https://169.254.169.254/latest/meta-data/",
    "https://100.64.0.1/",
    "https://224.0.0.1/",
    "https://240.0.0.1/",
    "https://0.0.0.0/",
    # IPv6: loopback, unique-local (fc00::/7), link-local, metadata, IPv4-mapped, NAT64, 6to4
    "https://[::1]/",
    "https://[fc00::1]/",
    "https://[fd12:3456::1]/",
    "https://[fd00:ec2::254]/",
    "https://[fe80::1]/",
    "https://[::ffff:127.0.0.1]/",
    "https://[::ffff:169.254.169.254]/",
    "https://[::ffff:a00:1]/",
    "https://[64:ff9b::a00:1]/",
    "https://[2002:a00:1::]/",
    # decimal, octal, hex and short numeric forms of 127.0.0.1
    "https://2130706433/",
    "https://017700000001/",
    "https://0177.0.0.1/",
    "https://0x7f.0.0.1/",
    "https://0x7f000001/",
    "https://127.1/",
    "https://127.0.1/",
]


@pytest.mark.parametrize("url", BLOCKED_URLS)
def test_blocked_urls_never_reach_the_network(url: str) -> None:
    resolved: list[str] = []

    def resolver(host: str) -> list[str]:
        resolved.append(host)
        return [PUBLIC_IP]

    fetcher, seen = make_fetcher(ok, resolver=resolver)
    with pytest.raises(f.BlockedURL):
        fetcher.fetch(url)
    assert seen == []
    assert resolved == []  # refused before any DNS lookup


@pytest.mark.parametrize(
    "addresses",
    [
        ["10.1.2.3"],
        ["127.0.0.1"],
        ["169.254.169.254"],
        ["100.64.1.1"],
        ["::1"],
        ["fc00::5"],
        ["::ffff:192.168.0.1"],
        [PUBLIC_IP, "127.0.0.1"],  # any blocked address refuses the host
    ],
)
def test_dns_resolving_to_internal_address_is_blocked(addresses: list[str]) -> None:
    fetcher, seen = make_fetcher(ok, resolver=lambda host: addresses)
    with pytest.raises(f.BlockedURL):
        fetcher.fetch("https://innocent.example.com/page")
    assert seen == []


def test_public_page_is_fetched_with_safe_headers(settings: Any) -> None:
    settings.OUTBOUND_USER_AGENT = "TamSquare-test/1.0"
    fetcher, seen = make_fetcher(ok)
    page = fetcher.fetch("https://www.example.com/pricing#plans")
    assert page.content.startswith(b"<html>")
    assert page.content_type == "text/html"
    assert page.ip == PUBLIC_IP
    request = seen[0]
    assert str(request.url) == "https://www.example.com/pricing"
    assert request.headers["user-agent"] == "TamSquare-test/1.0"
    assert "cookie" not in request.headers
    assert "authorization" not in request.headers


@pytest.mark.parametrize(
    "location",
    [
        "https://10.0.0.1/admin",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/",
        "http://www.example.com/insecure",
        "https://www.example.com:8080/",
        "https://internal.example.com/",  # resolves to a private address
    ],
)
def test_redirect_to_blocked_target_is_refused(location: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": location})

    def resolver(host: str) -> list[str]:
        return ["10.9.9.9"] if host == "internal.example.com" else [PUBLIC_IP]

    fetcher, seen = make_fetcher(handler, resolver=resolver)
    with pytest.raises(f.BlockedURL):
        fetcher.fetch("https://www.example.com/start")
    assert len(seen) == 1  # the blocked hop is never requested


def test_redirects_are_limited_and_cookies_not_replayed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        n = int(request.url.path.strip("/") or 0)
        return httpx.Response(
            302, headers={"location": f"/{n + 1}", "set-cookie": "session=abc; Path=/"}
        )

    fetcher, seen = make_fetcher(handler)
    with pytest.raises(f.FetchError, match="redirects"):
        fetcher.fetch("https://www.example.com/0")
    assert len(seen) == f.MAX_REDIRECTS + 1
    assert all("cookie" not in r.headers for r in seen)


def test_redirect_within_limit_is_followed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/old":
            return httpx.Response(301, headers={"location": "https://cdn.example.org/new"})
        return ok(request)

    fetcher, _seen = make_fetcher(handler)
    page = fetcher.fetch("https://www.example.com/old")
    assert page.url == "https://cdn.example.org/new"


def _chunks(total: int, size: int = 64 * 1024) -> Iterator[bytes]:
    sent = 0
    while sent < total:
        yield b"a" * size
        sent += size


def test_oversized_streamed_body_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers=HTML, content=_chunks(2 * 1024 * 1024))

    fetcher, _seen = make_fetcher(handler, max_bytes=1024 * 1024)
    with pytest.raises(f.ResponseTooLarge):
        fetcher.fetch("https://www.example.com/huge")


def test_declared_oversized_body_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers=HTML, content=b"x" * (6 * 1024 * 1024))

    fetcher, _seen = make_fetcher(handler)  # default 5 MB cap
    with pytest.raises(f.ResponseTooLarge):
        fetcher.fetch("https://www.example.com/huge")


@pytest.mark.parametrize("content_type", ["application/json", "image/png", "application/zip", ""])
def test_disallowed_content_types(content_type: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": content_type}, content=b"{}")

    fetcher, _seen = make_fetcher(handler)
    with pytest.raises(f.DisallowedContentType):
        fetcher.fetch("https://www.example.com/data")


class RecordingBackend(httpcore.NetworkBackend):
    def __init__(self) -> None:
        self.calls: list[tuple[str, int]] = []

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.NetworkStream:
        self.calls.append((host, port))
        raise httpcore.ConnectError("test backend: no network")


def test_connection_is_pinned_to_vetted_ip_despite_dns_rebinding() -> None:
    """The first lookup answers a public IP, later lookups a private one (rebinding). The
    fetcher resolves once per hop and the transport connects only to the vetted IP."""
    answers = iter([[PUBLIC_IP], ["127.0.0.1"], ["127.0.0.1"]])
    lookups: list[str] = []

    def rebinding_resolver(host: str) -> list[str]:
        lookups.append(host)
        return next(answers)

    backend = RecordingBackend()
    fetcher = f.SafeFetcher(
        resolver=rebinding_resolver,
        transport_factory=lambda host, ip: f.PinnedTransport({host: ip}, inner_backend=backend),
        respect_robots=False,
        pacer=f.DomainPacer(0),
    )
    with pytest.raises(f.FetchError, match="transport error"):
        fetcher.fetch("https://rebind.example.com/")
    assert lookups == ["rebind.example.com"]
    assert backend.calls == [(PUBLIC_IP, 443)]


def test_pinned_backend_refuses_unvetted_hosts_and_ports() -> None:
    backend = f.PinnedNetworkBackend({"www.example.com": PUBLIC_IP}, inner=RecordingBackend())
    with pytest.raises(httpcore.ConnectError, match="not vetted"):
        backend.connect_tcp("other.example.com", 443)
    with pytest.raises(httpcore.ConnectError, match="not vetted"):
        backend.connect_tcp("www.example.com", 80)
    with pytest.raises(httpcore.ConnectError):
        backend.connect_unix_socket("/var/run/docker.sock")


def test_robots_txt_is_respected() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(
                200,
                headers={"content-type": "text/plain"},
                content=b"User-agent: *\nDisallow: /private\n",
            )
        return ok(request)

    fetcher, _seen = make_fetcher(handler)
    fetcher.respect_robots = True
    assert fetcher.fetch("https://www.example.com/public").status_code == 200
    with pytest.raises(f.RobotsDisallowed):
        fetcher.fetch("https://www.example.com/private/report")
