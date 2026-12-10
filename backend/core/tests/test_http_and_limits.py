"""Outbound client: allow-list, redirects, retries; Redis token bucket; storage keys."""

from __future__ import annotations

import uuid
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import redis
from django.conf import settings

from core.http import HostNotAllowed, OutboundError, SourceHttpClient
from core.ratelimit import DailyQuotaExceeded, Limits, RateLimitExceeded, TokenBucketLimiter
from core.storage import LocalStorage, sign_download, unsign_download, validate_key


def _client(handler: httpx.MockTransport, **kwargs: object) -> SourceHttpClient:
    return SourceHttpClient(
        slug="test",
        allowed_hosts=frozenset({"api.example.org"}),
        transport=handler,
        **kwargs,  # type: ignore[arg-type]
    )


def test_only_https_on_allowed_hosts() -> None:
    client = _client(httpx.MockTransport(lambda r: httpx.Response(200)))
    for url in (
        "http://api.example.org/x",
        "https://evil.example.org/x",
        "https://api.example.org:8443/x",
        "https://169.254.169.254/latest/meta-data",
    ):
        with pytest.raises(HostNotAllowed):
            client.get(url)


def test_redirect_off_the_allow_list_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://internal.local/secret"})

    with pytest.raises(HostNotAllowed):
        _client(httpx.MockTransport(handler)).get("https://api.example.org/start")


def test_retries_on_503_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("core.http.time.sleep", lambda s: None)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(503 if calls["n"] < 3 else 200, json={"ok": True})

    response = _client(httpx.MockTransport(handler)).get("https://api.example.org/data")
    assert response.status_code == 200
    assert calls["n"] == 3


def test_transport_errors_give_a_key_free_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("core.http.time.sleep", lambda s: None)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    with pytest.raises(OutboundError) as info:
        _client(httpx.MockTransport(handler)).get(
            "https://api.example.org/data", params={"key": "secret-key-12345"}
        )
    assert "secret-key-12345" not in str(info.value)


def test_response_url_is_redacted() -> None:
    client = _client(httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    response = client.get("https://api.example.org/data", params={"key": "secret-key-12345"})
    assert "secret-key-12345" not in response.url_redacted


@pytest.fixture
def limiter() -> TokenBucketLimiter:
    client = redis.Redis.from_url(settings.REDIS_URL)
    try:
        client.ping()
    except redis.RedisError:
        pytest.skip("Redis is not reachable")
    return TokenBucketLimiter(client, prefix=f"test:{uuid.uuid4()}", max_wait_seconds=0.05)


def test_token_bucket_allows_burst_then_waits(limiter: TokenBucketLimiter) -> None:
    limits = Limits(per_second=Decimal("2"))
    assert limiter.try_acquire("src", limits) == 0.0
    assert limiter.try_acquire("src", limits) == 0.0
    assert limiter.try_acquire("src", limits) > 0
    slow = Limits(per_second=Decimal("0.01"))
    limiter.acquire("slow", slow)  # the bucket starts full
    with pytest.raises(RateLimitExceeded):
        limiter.acquire("slow", slow)  # next token is 100 s away; max wait is 0.05 s


def test_daily_quota(limiter: TokenBucketLimiter) -> None:
    limits = Limits(per_day=2)
    limiter.acquire("quota", limits)
    limiter.acquire("quota", limits)
    with pytest.raises(DailyQuotaExceeded):
        limiter.acquire("quota", limits)


def test_storage_keys_cannot_escape_root(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    storage.put("snapshots/x/ab/file.json", b"{}")
    assert storage.get("snapshots/x/ab/file.json") == b"{}"
    for bad in ("../etc/passwd", "snapshots/../../x", "/abs/path", "snapshots"):
        with pytest.raises(ValueError):
            validate_key(bad)


def test_signed_download_tokens_round_trip() -> None:
    token = sign_download("snapshots/x/ab/file.json")
    assert unsign_download(token) == "snapshots/x/ab/file.json"
