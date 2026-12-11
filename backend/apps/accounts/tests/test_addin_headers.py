"""Add-in bearer calls: response headers, CORS exposure, throttle and token-type checks.

Complements test_addin_auth.py (security.md §4.3, §4.4, §8; AD-14). The add-in task pane itself is
served by the add-in host, not Django, so only the API side is checked here.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from rest_framework.settings import api_settings
from rest_framework.test import APIClient

from apps.accounts.auth.bearer import AddinRefreshToken
from apps.accounts.models import User
from core.throttles import AuthIPThrottle
from tests.factories import PASSWORD
from tests.test_security_headers import missing_headers

pytestmark = pytest.mark.django_db

ADDIN_ORIGIN = "https://localhost:3000"


def _bearer_client(user: User) -> APIClient:
    client = APIClient(enforce_csrf_checks=True)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AddinRefreshToken.for_user(user).access_token}")
    return client


@pytest.fixture
def addin_cors(settings: Any) -> None:
    settings.CORS_ALLOWED_ORIGINS = [ADDIN_ORIGIN]


@pytest.fixture
def tight_auth_rate() -> Iterator[None]:
    rates: dict[str, Any] = dict(api_settings.DEFAULT_THROTTLE_RATES)
    rates["auth"] = "2/minute"
    original = AuthIPThrottle.THROTTLE_RATES
    AuthIPThrottle.THROTTLE_RATES = rates
    yield
    AuthIPThrottle.THROTTLE_RATES = original


# --- Security headers and cookies on add-in responses --------------------------------------------


def test_bearer_responses_are_locked_down_and_set_no_cookies(analyst: User) -> None:
    client = _bearer_client(analyst)
    ok = client.get("/api/v1/auth/me", HTTP_ORIGIN=ADDIN_ORIGIN)
    bad = APIClient().get("/api/v1/auth/me", HTTP_AUTHORIZATION="Bearer not-a-jwt")
    token = APIClient().post(
        "/api/v1/auth/addin/token", {"email": analyst.email, "password": PASSWORD}, format="json"
    )
    refresh = APIClient().post("/api/v1/auth/addin/refresh", {"refresh": "x"}, format="json")
    assert [r.status_code for r in (ok, bad, token, refresh)] == [200, 401, 200, 401]
    for response in (ok, bad, token, refresh):
        assert missing_headers(response) == []  # nosniff, frame-ancestors 'none', CSP, ...
        assert not response.cookies  # bearer mode never sets cookies (so no CSRF or session)
    assert token["Cache-Control"] == "no-store"


def test_actual_cors_response_exposes_request_id_without_credentials(
    analyst: User, addin_cors: None
) -> None:
    client = _bearer_client(analyst)
    response = client.get("/api/v1/auth/me", HTTP_ORIGIN=ADDIN_ORIGIN)
    assert response["Access-Control-Allow-Origin"] == ADDIN_ORIGIN
    assert "Access-Control-Allow-Credentials" not in response
    assert "origin" in response["Vary"].lower()
    exposed = {h.strip().lower() for h in response["Access-Control-Expose-Headers"].split(",")}
    assert {"x-request-id", "retry-after"} <= exposed
    assert response["X-Request-ID"]  # the add-in shows this in error messages

    foreign = client.get("/api/v1/auth/me", HTTP_ORIGIN="https://evil.example.com")
    assert "Access-Control-Allow-Origin" not in foreign


def test_throttled_token_endpoint_is_readable_by_the_addin(
    analyst: User, addin_cors: None, tight_auth_rate: None
) -> None:
    client = APIClient()
    codes = []
    for _ in range(3):
        response = client.post(
            "/api/v1/auth/addin/token",
            {"email": analyst.email, "password": "wrong-password-123"},
            format="json",
            HTTP_ORIGIN=ADDIN_ORIGIN,
        )
        codes.append(response.status_code)
    assert codes == [401, 401, 429]
    assert response.json()["error"]["code"] == "rate_limited"
    assert response["Retry-After"]
    assert response["Access-Control-Allow-Origin"] == ADDIN_ORIGIN  # CORS wraps the 429
    assert missing_headers(response) == []


def test_throttle_also_covers_addin_refresh(tight_auth_rate: None) -> None:
    client = APIClient()
    codes = [
        client.post("/api/v1/auth/addin/refresh", {"refresh": "x"}, format="json").status_code
        for _ in range(3)
    ]
    assert codes == [401, 401, 429]


# --- Token type and account state ----------------------------------------------------------------


def test_add_in_refresh_token_is_not_a_bearer_access_token(analyst: User) -> None:
    refresh = str(AddinRefreshToken.for_user(analyst))
    response = APIClient().get("/api/v1/auth/me", HTTP_AUTHORIZATION=f"Bearer {refresh}")
    assert response.status_code == 401


def test_bearer_is_rejected_after_the_user_is_deactivated(analyst: User) -> None:
    client = _bearer_client(analyst)
    assert client.get("/api/v1/auth/me").status_code == 200
    User.objects.filter(pk=analyst.pk).update(is_active=False)
    assert client.get("/api/v1/auth/me").status_code == 401


def test_refresh_is_rejected_after_the_user_is_deactivated(analyst: User) -> None:
    refresh = str(AddinRefreshToken.for_user(analyst))
    User.objects.filter(pk=analyst.pk).update(is_active=False)
    response = APIClient().post("/api/v1/auth/addin/refresh", {"refresh": refresh}, format="json")
    assert response.status_code == 401
