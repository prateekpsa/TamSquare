"""Security headers and auth cookie flags per endpoint type (security.md §4.1, §8, §13, §15).

In-process check of the Django stack. Headers a reverse proxy may add in staging are not
covered here; production settings are checked in a subprocess with dummy env vars.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from django.conf import settings
from django.test import Client
from rest_framework.test import APIClient

from apps.accounts.auth.cookies import ACCESS_COOKIE, REFRESH_COOKIE, REFRESH_COOKIE_PATH
from apps.accounts.models import User
from core.storage import get_storage, sign_download
from tests.factories import PASSWORD, EstimateFactory, SnapshotFactory
from tests.fixtures import csrf_token

BACKEND = Path(__file__).resolve().parents[1]

EXPECTED = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
}


def missing_headers(response: Any) -> list[str]:
    problems = [
        f"{name}={response.get(name)!r}"
        for name, value in EXPECTED.items()
        if response.get(name) != value
    ]
    csp = response.get("Content-Security-Policy", "")
    for directive in ("default-src 'self'", "frame-ancestors 'none'", "script-src 'self'"):
        if directive not in csp:
            problems.append(f"CSP lacks {directive}")
    policy = response.get("Permissions-Policy", "")
    for feature in ("camera=()", "microphone=()", "geolocation=()"):
        if feature not in policy:
            problems.append(f"Permissions-Policy lacks {feature}")
    return problems


def _json_api(analyst: User, client_for: Callable[..., APIClient]) -> Any:
    return client_for(analyst).get("/api/v1/auth/me")


def _json_list(analyst: User, client_for: Callable[..., APIClient]) -> Any:
    return client_for(analyst).get("/api/v1/estimates")


def _sse(analyst: User, client_for: Callable[..., APIClient]) -> Any:
    estimate = EstimateFactory.create(created_by=analyst)
    response = client_for(analyst).get(f"/api/v1/estimates/{estimate.pk}/events")
    assert response["Content-Type"].startswith("text/event-stream")
    response.close()  # headers are what matter; do not consume the live stream
    return response


def _download(analyst: User, client_for: Callable[..., APIClient]) -> Any:
    data = b'{"rows": [["ESTAB", "2023"], ["123", "2023"]]}'
    sha = hashlib.sha256(data).hexdigest()
    key = f"snapshots/test/{sha}.json"
    get_storage().put(key, data)
    SnapshotFactory.create(content_sha256=sha, storage_key=key, byte_size=len(data))
    response = Client().get(f"/api/v1/snapshots/download/{sign_download(key)}")
    assert response.status_code == 200
    assert response["Content-Disposition"].startswith("attachment;")
    return response


def _health(analyst: User, client_for: Callable[..., APIClient]) -> Any:
    return Client().get("/health/live")


def _not_found(analyst: User, client_for: Callable[..., APIClient]) -> Any:
    response = Client().get("/no/such/page")
    assert response.status_code == 404
    return response


def _unauthenticated(analyst: User, client_for: Callable[..., APIClient]) -> Any:
    response = client_for(None).get("/api/v1/auth/me")
    assert response.status_code == 401
    return response


def _csrf_failure(analyst: User, client_for: Callable[..., APIClient]) -> Any:
    response = client_for(None).post(
        "/api/v1/auth/login", {"email": "a@example.com", "password": "x"}, format="json"
    )
    assert response.status_code == 403
    return response


def _admin_html(analyst: User, client_for: Callable[..., APIClient]) -> Any:
    response = Client().get(f"/{settings.ADMIN_PATH}login/")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/html")
    return response


def _payload_too_large(analyst: User, client_for: Callable[..., APIClient]) -> Any:
    body = json.dumps({"email": "a@example.com", "password": "x" * 70_000})
    response = Client().post("/api/v1/auth/login", body, content_type="application/json")
    assert response.status_code == 413
    return response


ENDPOINTS = {
    "json_api": (200, _json_api),
    "json_list": (200, _json_list),
    "sse": (200, _sse),
    "file_download": (200, _download),
    "health": (200, _health),
    "error_404": (404, _not_found),
    "error_401": (401, _unauthenticated),
    "error_csrf_403": (403, _csrf_failure),
    "admin_html": (200, _admin_html),
}


@pytest.mark.django_db
@pytest.mark.parametrize("kind", list(ENDPOINTS))
def test_security_headers_present(
    kind: str, analyst: User, client_for: Callable[..., APIClient]
) -> None:
    expected_status, call = ENDPOINTS[kind]
    response = call(analyst, client_for)
    assert response.status_code == expected_status
    assert missing_headers(response) == []


@pytest.mark.django_db
def test_security_headers_on_413(analyst: User, client_for: Callable[..., APIClient]) -> None:
    response = _payload_too_large(analyst, client_for)
    assert missing_headers(response) == []


# --- Auth cookies -------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("secure", [True, False])
def test_login_and_refresh_cookie_flags(settings: Any, analyst: User, secure: bool) -> None:
    settings.AUTH_COOKIE_SECURE = secure
    client = APIClient(enforce_csrf_checks=True)
    token = csrf_token(client)
    login = client.post(
        "/api/v1/auth/login",
        {"email": analyst.email, "password": PASSWORD},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert login.status_code == 200
    refresh = client.post("/api/v1/auth/refresh", HTTP_X_CSRFTOKEN=token)
    assert refresh.status_code in (200, 204)

    for response in (login, refresh):
        access = response.cookies[ACCESS_COOKIE]
        assert access["httponly"] is True
        assert access["samesite"] == "Lax"
        assert access["path"] == "/"
        assert bool(access["secure"]) is secure
        assert int(access["max-age"]) == 600
        refresh_cookie = response.cookies[REFRESH_COOKIE]
        assert refresh_cookie["httponly"] is True
        assert refresh_cookie["samesite"] == "Strict"
        assert refresh_cookie["path"] == REFRESH_COOKIE_PATH
        assert bool(refresh_cookie["secure"]) is secure
        assert int(refresh_cookie["max-age"]) == 8 * 3600
    # Tokens are never in the response body.
    assert ACCESS_COOKIE not in login.content.decode()
    assert str(login.cookies[ACCESS_COOKIE].value) not in login.content.decode()


# --- HSTS / SSL redirect --------------------------------------------------------------------


@pytest.mark.django_db
def test_hsts_and_ssl_redirect_when_enabled(settings: Any) -> None:
    settings.SECURE_SSL_REDIRECT = True
    settings.SECURE_HSTS_SECONDS = 31_536_000
    settings.SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    plain = Client().get("/health/live")
    assert plain.status_code == 301
    assert plain["Location"].startswith("https://")
    secure = Client().get("/health/live", secure=True)
    assert secure.status_code == 200
    assert secure["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"


SETTINGS_PROBE = """
import importlib, json, sys
m = importlib.import_module(sys.argv[1])
names = ["DEBUG", "SECURE_SSL_REDIRECT", "SECURE_HSTS_SECONDS", "SECURE_HSTS_INCLUDE_SUBDOMAINS",
         "SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE", "AUTH_COOKIE_SECURE",
         "SECURE_CONTENT_TYPE_NOSNIFF", "SECURE_REFERRER_POLICY", "X_FRAME_OPTIONS",
         "CORS_ALLOW_CREDENTIALS"]
out = {n: getattr(m, n, None) for n in names}
out["SECURE_PROXY_SSL_HEADER_SET"] = getattr(m, "SECURE_PROXY_SSL_HEADER", None) is not None
out["DB_SSLMODE"] = m.DATABASES["default"].get("OPTIONS", {}).get("sslmode")
out["CSP_FRAME_ANCESTORS_NONE"] = "frame-ancestors 'none'" in m.CONTENT_SECURITY_POLICY
print(json.dumps(out))
"""


@pytest.mark.parametrize("module", ["config.settings.production", "config.settings.staging"])
def test_production_settings_enable_transport_security(module: str) -> None:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"AUTH_COOKIE_SECURE", "DJANGO_BEHIND_TRUSTED_PROXY", "DJANGO_DEBUG"}
    }
    env.update(
        {
            "DJANGO_SETTINGS_MODULE": module,
            # Dummy values only; production.py's start-up checks need them to look valid.
            "DJANGO_SECRET_KEY": "dummy-secret-" + "x" * 50,
            "JWT_SIGNING_KEY": "dummy-jwt-" + "y" * 50,
            "DATABASE_URL": "postgres://app:dummy@db.invalid:5432/tamsquare",
            "REDIS_URL": "redis://redis.invalid:6379/0",
            "DJANGO_ALLOWED_HOSTS": "tamsquare.example.com",
            "CSRF_TRUSTED_ORIGINS": "https://tamsquare.example.com",
            "CORS_ALLOWED_ORIGINS": "https://addin.example.com",
            "DJANGO_ADMIN_PATH": "ops-admin/",
        }
    )
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", SETTINGS_PROBE, module],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    values = json.loads(result.stdout.strip().splitlines()[-1])
    assert values == {
        "DEBUG": False,
        "SECURE_SSL_REDIRECT": True,
        "SECURE_HSTS_SECONDS": 31_536_000,
        "SECURE_HSTS_INCLUDE_SUBDOMAINS": True,
        "SESSION_COOKIE_SECURE": True,
        "CSRF_COOKIE_SECURE": True,
        "AUTH_COOKIE_SECURE": True,
        "SECURE_CONTENT_TYPE_NOSNIFF": True,
        "SECURE_REFERRER_POLICY": "strict-origin-when-cross-origin",
        "X_FRAME_OPTIONS": "DENY",
        "CORS_ALLOW_CREDENTIALS": False,
        "SECURE_PROXY_SSL_HEADER_SET": False,
        "DB_SSLMODE": "require",
        "CSP_FRAME_ANCESTORS_NONE": True,
    }
