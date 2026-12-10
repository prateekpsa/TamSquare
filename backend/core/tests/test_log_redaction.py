"""No secrets in logs (security.md §10, §15): log capture with real-looking keys.

Logging is configured exactly as the app does it (core.logging.configure_logging with the JSON
renderer), the root handler is pointed at a buffer, and lines are emitted that carry keys in
URLs, params, headers, nested dicts, exception messages and stdlib (foreign) records. The
outbound client (core/http.py) and the httpx/httpcore loggers are covered too.

Fake keys are derived at runtime so secret scanners do not flag this file.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
from collections.abc import Iterator

import httpx
import pytest
from django.test import Client

from core.http import OutboundError, SourceHttpClient
from core.logging import configure_logging, get_logger
from core.redaction import reset_secret_cache


def _fake(seed: str, length: int = 40, prefix: str = "") -> str:
    return prefix + hashlib.sha256(f"tamsquare-log-test:{seed}".encode()).hexdigest()[:length]


# Secrets that live in environment variables (the app's rule: every key comes from the env).
ENV_SECRETS: dict[str, str] = {
    "CENSUS_API_KEY": _fake("census"),
    "BEA_USER_ID": _fake("bea", 36).upper(),
    "BLS_API_KEY": _fake("bls", 32),
    "COMTRADE_SUBSCRIPTION_KEY": _fake("comtrade", 32),
    "ADZUNA_APP_ID": _fake("adzuna-id", 8),
    "ADZUNA_APP_KEY": _fake("adzuna-key", 32),
    "TAVILY_API_KEY": _fake("tavily", 32, "tvly-"),
    "GROQ_API_KEY": _fake("groq", 52, "gsk_"),
    "GEMINI_API_KEY": _fake("gemini", 35, "AIza"),
    "ENTRA_CLIENT_SECRET": _fake("entra", 40),
    "POSTGRES_PASSWORD": _fake("postgres", 24),
    "REDIS_PASSWORD": _fake("redis", 24),
    "DJANGO_SECRET_KEY": _fake("django", 50),
}
# Values that are NOT in the environment: only name-based redaction can catch these.
NON_ENV_KEY = _fake("not-in-env-key", 32)
NON_ENV_TOKEN = _fake("not-in-env-token", 48)
ALL_SECRETS = (*ENV_SECRETS.values(), NON_ENV_KEY, NON_ENV_TOKEN)

HOST = "api.example.org"


@pytest.fixture
def log_buffer(monkeypatch: pytest.MonkeyPatch) -> Iterator[io.StringIO]:
    for name, value in ENV_SECRETS.items():
        monkeypatch.setenv(name, value)
    reset_secret_cache()
    configure_logging(json_logs=True, level="DEBUG")
    buffer = io.StringIO()
    root = logging.getLogger()
    assert len(root.handlers) == 1
    root.handlers[0].setStream(buffer)  # type: ignore[attr-defined]
    yield buffer
    reset_secret_cache()
    configure_logging(json_logs=False, level="WARNING")  # as config/settings/test.py


def _lines(buffer: io.StringIO) -> list[dict[str, object]]:
    lines = [json.loads(line) for line in buffer.getvalue().splitlines() if line.strip()]
    assert lines, "nothing was captured"
    return lines


def _assert_no_secrets(buffer: io.StringIO, secrets: tuple[str, ...] = ALL_SECRETS) -> None:
    text = buffer.getvalue()
    leaked = [i for i, s in enumerate(secrets) if s in text]
    assert not leaked, f"secret(s) #{leaked} leaked into the log output"


def _events(buffer: io.StringIO) -> list[object]:
    return [line.get("event") for line in _lines(buffer)]


def test_fields_urls_params_headers_and_nested_dicts(log_buffer: io.StringIO) -> None:
    census = ENV_SECRETS["CENSUS_API_KEY"]
    bea = ENV_SECRETS["BEA_USER_ID"]
    log = get_logger("tamsquare.test")
    log.info(
        "source_call",
        url=f"https://api.census.gov/data/2022/cbp?get=ESTAB&key={census}",
        params={"key": NON_ENV_KEY, "UserID": bea, "year": "2023"},
        headers={
            "Authorization": f"Bearer {NON_ENV_TOKEN}",
            "Ocp-Apim-Subscription-Key": NON_ENV_KEY,
            "x-api-key": NON_ENV_KEY,
            "Cookie": f"tam_access={NON_ENV_TOKEN}",
            "Accept": "application/json",
        },
        request={
            "query": [("registrationkey", ENV_SECRETS["BLS_API_KEY"])],
            "body": {"api_key": NON_ENV_KEY, "nested": {"client_secret": NON_ENV_TOKEN}},
            "dsn": f"postgres://tamsquare:{ENV_SECRETS['POSTGRES_PASSWORD']}@db:5432/tam",
        },
        password=NON_ENV_TOKEN,
        access_token=NON_ENV_TOKEN,
    )
    log.warning(f"calling https://{HOST}/v1?app_key={ENV_SECRETS['ADZUNA_APP_KEY']}")
    log.info("positional %s %s", ENV_SECRETS["GROQ_API_KEY"], ENV_SECRETS["GEMINI_API_KEY"])
    assert _events(log_buffer)[0] == "source_call"
    _assert_no_secrets(log_buffer)
    line = _lines(log_buffer)[0]
    assert line["params"] == {"key": "[REDACTED]", "UserID": "[REDACTED]", "year": "2023"}
    assert "Accept" in str(line["headers"])  # non-secret values survive


def test_exception_messages_and_tracebacks(log_buffer: io.StringIO) -> None:
    tavily = ENV_SECRETS["TAVILY_API_KEY"]
    entra = ENV_SECRETS["ENTRA_CLIENT_SECRET"]
    log = get_logger("tamsquare.test")
    try:
        try:
            raise ValueError(f"upstream said: bad client_secret {entra}")
        except ValueError as inner:
            raise RuntimeError(f"POST https://api.tavily.com/search key={tavily}") from inner
    except RuntimeError as exc:
        log.exception("search_failed")
        log.warning("search_failed_str", error=str(exc))
        logging.getLogger("apps.evidence.search").exception("stdlib exception path")
    _assert_no_secrets(log_buffer)
    text = log_buffer.getvalue()
    assert "Traceback" in text and "RuntimeError" in text  # tracebacks are still logged


def test_stdlib_foreign_records_are_redacted(log_buffer: io.StringIO) -> None:
    comtrade = ENV_SECRETS["COMTRADE_SUBSCRIPTION_KEY"]
    logging.getLogger("apps.sources.connectors").warning(
        "GET %s failed with %d",
        f"https://comtradeapi.un.org/data/v1/get?subscription-key={comtrade}",
        401,
    )
    logging.getLogger("celery.worker").error(
        "redis://:%s@127.0.0.1:6379/0 unreachable", ENV_SECRETS["REDIS_PASSWORD"]
    )
    assert len(_lines(log_buffer)) == 2
    _assert_no_secrets(log_buffer)


def test_httpx_and_httpcore_do_not_log_request_urls(log_buffer: io.StringIO) -> None:
    # Even with LOG_LEVEL=DEBUG, httpx/httpcore stay at WARNING (they log full URLs).
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
    assert logging.getLogger("httpcore").getEffectiveLevel() >= logging.WARNING
    assert logging.getLogger("httpcore.http11").getEffectiveLevel() >= logging.WARNING
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    with httpx.Client(transport=transport) as client:
        client.get(f"https://{HOST}/data", params={"api_key": NON_ENV_KEY})
    get_logger("tamsquare.test").info("marker")
    assert _events(log_buffer) == ["marker"]
    _assert_no_secrets(log_buffer)


def test_httpx_at_info_still_has_env_keys_scrubbed(log_buffer: io.StringIO) -> None:
    """Defence in depth: if someone lowers the httpx level, env-held keys are still scrubbed."""
    httpx_logger = logging.getLogger("httpx")
    httpx_logger.setLevel(logging.INFO)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    with httpx.Client(transport=transport) as client:
        client.get(f"https://{HOST}/data", params={"key": ENV_SECRETS["CENSUS_API_KEY"]})
    assert any("HTTP Request" in str(e) for e in _events(log_buffer))
    _assert_no_secrets(log_buffer, tuple(ENV_SECRETS.values()))


def test_outbound_client_logging(log_buffer: io.StringIO, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("core.http.time.sleep", lambda seconds: None)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503)
        if request.url.path == "/start":
            location = f"https://{HOST}/final?api_key={NON_ENV_KEY}&UserID={NON_ENV_TOKEN}"
            return httpx.Response(302, headers={"location": location})
        return httpx.Response(200, json={"echo": ENV_SECRETS["BEA_USER_ID"]})

    client = SourceHttpClient(
        slug="test", allowed_hosts=frozenset({HOST}), transport=httpx.MockTransport(handler)
    )
    response = client.get(
        f"https://{HOST}/start",
        params={"key": NON_ENV_KEY, "UserID": ENV_SECRETS["BEA_USER_ID"], "year": "2023"},
        headers={"Authorization": f"Bearer {NON_ENV_TOKEN}"},
    )
    assert response.status_code == 200
    assert NON_ENV_KEY not in response.url_redacted

    def failing(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url}", request=request)

    failing_client = SourceHttpClient(
        slug="test", allowed_hosts=frozenset({HOST}), transport=httpx.MockTransport(failing)
    )
    with pytest.raises(OutboundError) as info:
        failing_client.get(f"https://{HOST}/data", params={"key": NON_ENV_KEY})
    get_logger("tamsquare.test").exception("connector_failed", exc_info=info.value)

    events = _events(log_buffer)
    assert events.count("outbound_request") == 2  # 503 (retried) then 200 after the redirect
    assert "outbound_transport_error" in events
    _assert_no_secrets(log_buffer)


def test_access_log_has_path_only(log_buffer: io.StringIO) -> None:
    response = Client().get(f"/health/live?token={NON_ENV_TOKEN}&api_key={NON_ENV_KEY}")
    assert response.status_code == 200
    access = [line for line in _lines(log_buffer) if line.get("event") == "request"]
    assert access and access[0]["path"] == "/health/live"
    _assert_no_secrets(log_buffer)


# --- Former gaps (security_review.md), fixed in core/redaction.py --------------------------
# Exception objects and bytes values, secret query parameters inside free strings, and names
# such as private_key / X-Goog-Api-Key / credentials are now redacted as well.


def test_gap_exception_object_value(log_buffer: io.StringIO) -> None:
    exc = RuntimeError(f"401 for key={ENV_SECRETS['CENSUS_API_KEY']}")
    get_logger("tamsquare.test").warning("probe", error=exc)
    _assert_no_secrets(log_buffer)


def test_gap_bytes_value(log_buffer: io.StringIO) -> None:
    body = f'{{"UserID":"{ENV_SECRETS["BEA_USER_ID"]}"}}'.encode()
    get_logger("tamsquare.test").warning("probe", body=body)
    _assert_no_secrets(log_buffer)


def test_gap_non_env_key_in_url_field(log_buffer: io.StringIO) -> None:
    get_logger("tamsquare.test").info("probe", url=f"https://{HOST}/x?api_key={NON_ENV_KEY}")
    _assert_no_secrets(log_buffer)


def test_gap_other_secret_names(log_buffer: io.StringIO) -> None:
    get_logger("tamsquare.test").info(
        "probe",
        headers={"X-Goog-Api-Key": NON_ENV_KEY},
        private_key=NON_ENV_KEY,
        credentials=NON_ENV_TOKEN,
    )
    _assert_no_secrets(log_buffer)
