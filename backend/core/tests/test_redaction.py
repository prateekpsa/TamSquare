from __future__ import annotations

from collections.abc import Iterator

import pytest

from core.redaction import (
    REDACTED,
    redact_bytes,
    redact_headers,
    redact_params,
    redact_text,
    redact_url,
    reset_secret_cache,
    scrub_mapping,
)


@pytest.fixture
def secret_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    value = "s3cr3t-value-ABCDEF123456"
    monkeypatch.setenv("SOME_SOURCE_API_KEY", value)
    reset_secret_cache()
    yield value
    reset_secret_cache()


@pytest.mark.parametrize(
    "param", ["key", "api_key", "UserID", "registrationkey", "subscription-key", "app_key"]
)
def test_redact_url_strips_each_key_parameter(param: str) -> None:
    url = f"https://api.example.org/data?get=ESTAB&{param}=abc123def456&for=us:*"
    redacted = redact_url(url)
    assert "abc123def456" not in redacted
    assert f"{param}={REDACTED.replace('[', '%5B').replace(']', '%5D')}" in redacted or (
        f"{param}={REDACTED}" in redacted
    )
    assert "get=ESTAB" in redacted


def test_redact_url_removes_userinfo() -> None:
    assert "user:pass" not in redact_url("https://user:pass@example.org/path")


def test_known_secret_values_are_scrubbed_everywhere(secret_env: str) -> None:
    assert secret_env not in redact_text(f"echo {secret_env} back")
    body = f'{{"ParameterName":"USERID","ParameterValue":"{secret_env}"}}'.encode()
    assert secret_env.encode() not in redact_bytes(body)


def test_extra_secrets_are_scrubbed() -> None:
    assert "only-in-this-call-123" not in redact_text(
        "x only-in-this-call-123 y", ["only-in-this-call-123"]
    )


def test_params_headers_and_nested_mappings() -> None:
    assert redact_params({"key": "k", "year": "2023"}) == {"key": REDACTED, "year": "2023"}
    assert redact_headers({"Ocp-Apim-Subscription-Key": "k", "Accept": "json"}) == {
        "Ocp-Apim-Subscription-Key": REDACTED,
        "Accept": "json",
    }
    nested = scrub_mapping({"outer": {"password": "p", "list": [{"token": "t", "ok": 1}]}})
    assert nested == {"outer": {"password": REDACTED, "list": [{"token": REDACTED, "ok": 1}]}}
