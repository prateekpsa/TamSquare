"""Opt-in response cache of the outbound client (SOURCE_RESPONSE_CACHE_TTL_SECONDS)."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from django.core.cache import cache

from core.http import HostNotAllowed, OutboundResponse, SourceHttpClient

URL = "https://api.example.org/data"
SECRET = "super-secret-key-98765"


@pytest.fixture(autouse=True)
def _enabled(settings: Any) -> None:
    cache.clear()
    settings.SOURCE_RESPONSE_CACHE_TTL_SECONDS = 3600
    settings.SOURCE_RESPONSE_CACHE_BYPASS = False


class Server:
    """MockTransport handler that counts the requests that reach the 'network'."""

    def __init__(self, status: int = 200, body: Any = None, echo_key: bool = False) -> None:
        self.status = status
        self.body = {"ok": True} if body is None else body
        self.echo_key = echo_key
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body = dict(self.body)
        if self.echo_key:
            body["echo"] = request.url.params.get("api_key", "")
        return httpx.Response(self.status, json=body)


def _client(server: Server, *, cache_responses: bool = True, **kwargs: Any) -> SourceHttpClient:
    return SourceHttpClient(
        slug="test",
        allowed_hosts=frozenset({"api.example.org"}),
        transport=httpx.MockTransport(server),
        cache_responses=cache_responses,
        max_attempts=1,
        **kwargs,
    )


def test_second_identical_request_is_served_from_cache() -> None:
    server = Server()
    client = _client(server)
    first = client.get(URL, params={"q": "a"})
    second = client.get(URL, params={"q": "a"})
    assert len(server.requests) == 1
    assert (second.status_code, second.content, second.content_type) == (
        first.status_code,
        first.content,
        first.content_type,
    )
    assert second.url_redacted == first.url_redacted
    assert isinstance(second, OutboundResponse)


def test_different_params_miss() -> None:
    server = Server()
    client = _client(server)
    client.get(URL, params={"q": "a"})
    client.get(URL, params={"q": "b"})
    assert len(server.requests) == 2


def test_param_order_does_not_matter() -> None:
    server = Server()
    client = _client(server)
    client.get(URL, params=[("a", "1"), ("b", "2")])
    client.get(URL, params=[("b", "2"), ("a", "1")])
    assert len(server.requests) == 1


def test_ttl_zero_disables(settings: Any) -> None:
    settings.SOURCE_RESPONSE_CACHE_TTL_SECONDS = 0
    server = Server()
    client = _client(server)
    client.get(URL)
    client.get(URL)
    assert len(server.requests) == 2


def test_client_not_opted_in_never_caches() -> None:
    server = Server()
    client = _client(server, cache_responses=False)
    client.get(URL)
    client.get(URL)
    assert len(server.requests) == 2


def test_non_2xx_and_errors_are_not_cached() -> None:
    for status in (404, 429, 500):
        cache.clear()
        server = Server(status=status)
        client = _client(server)
        assert client.get(URL).status_code == status
        client.get(URL)
        assert len(server.requests) == 2, status


def test_transport_failure_is_not_cached() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("boom", request=request)
        return httpx.Response(200, json={"ok": True})

    client = SourceHttpClient(
        slug="test",
        allowed_hosts=frozenset({"api.example.org"}),
        transport=httpx.MockTransport(handler),
        cache_responses=True,
        max_attempts=1,
    )
    with pytest.raises(Exception, match="ConnectError"):
        client.get(URL)
    assert client.get(URL).status_code == 200
    client.get(URL)
    assert calls["n"] == 2  # the failure was not stored; the success was


def test_cache_key_excludes_secrets_and_ignores_key_value(monkeypatch: pytest.MonkeyPatch) -> None:
    server = Server()
    client = _client(server)
    key_a = client._cache_key(
        "GET", URL, {"q": "a", "api_key": SECRET}, {"Authorization": "Bearer " + SECRET}, None
    )
    key_b = client._cache_key(
        "GET", URL, {"q": "a", "api_key": "another-key-1234567"}, {"Authorization": "x"}, None
    )
    assert SECRET not in key_a
    assert key_a == key_b
    key_json = client._cache_key("POST", URL, None, None, {"q": 1, "registrationkey": SECRET})
    assert SECRET not in key_json
    other = client._cache_key("GET", URL, {"q": "b", "api_key": SECRET}, None, None)
    assert other != key_a


def test_secret_never_appears_in_cached_value_or_logs(
    capsys: pytest.CaptureFixture[str],
) -> None:
    server = Server(echo_key=True)
    client = _client(server)
    params = {"q": "a", "api_key": SECRET}
    client.get(URL, params=params)
    hit = client.get(URL, params=params)
    assert len(server.requests) == 1
    assert SECRET.encode() not in hit.content  # the echoed key is scrubbed from the stored copy
    key = client._cache_key("GET", URL, params, None, None)
    stored = cache.get(key)
    assert stored is not None
    assert SECRET not in repr(stored)
    captured = capsys.readouterr()
    assert SECRET not in captured.out + captured.err


def test_rate_limiter_not_charged_on_hit(settings: Any) -> None:
    settings.OUTBOUND_RATE_LIMITS_ENABLED = True

    class CountingLimiter:
        acquired = 0

        def acquire(self, slug: str, limits: Any, cost: int = 1) -> None:
            CountingLimiter.acquired += 1

    server = Server()
    client = _client(server, limiter=CountingLimiter())  # type: ignore[arg-type]
    client.get(URL)
    client.get(URL)
    client.get(URL)
    assert CountingLimiter.acquired == 1
    assert len(server.requests) == 1


def test_bypass_kwarg_and_setting_force_fresh_data(settings: Any) -> None:
    server = Server()
    client = _client(server)
    client.get(URL)
    client.get(URL, bypass_cache=True)
    assert len(server.requests) == 2
    settings.SOURCE_RESPONSE_CACHE_BYPASS = True
    client.get(URL)
    assert len(server.requests) == 3
    settings.SOURCE_RESPONSE_CACHE_BYPASS = False
    client.get(URL)  # the bypassed fetches refreshed the cache
    assert len(server.requests) == 3


def test_allow_list_is_checked_before_the_cache() -> None:
    server = Server()
    client = _client(server)
    key = client._cache_key("GET", "https://evil.example.org/data", None, None, None)
    cache.set(key, {"status_code": 200}, timeout=60)
    with pytest.raises(HostNotAllowed):
        client.get("https://evil.example.org/data")


def test_cache_outage_falls_back_to_live(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: Any, **kwargs: Any) -> Any:
        raise ConnectionError("redis down")

    monkeypatch.setattr("core.http.cache.get", boom)
    monkeypatch.setattr("core.http.cache.set", boom)
    server = Server()
    assert _client(server).get(URL).status_code == 200
