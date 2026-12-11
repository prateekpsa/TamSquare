"""Excel add-in bearer tokens, CORS and the sources endpoint (security.md §4.3, §4.4; AD-14)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.auth.bearer import AddinRefreshToken
from apps.accounts.auth.cookies import ACCESS_COOKIE, REFRESH_COOKIE
from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.estimates.models import CalcInput
from apps.estimates.tests.helpers import completed_estimate, industry_code, node, patch_background
from tests.factories import PASSWORD, DataSourceFactory, FactFactory
from tests.fixtures import csrf_token

pytestmark = pytest.mark.django_db

ADDIN_ORIGIN = "https://localhost:3000"


def issue(email: str, password: str = PASSWORD) -> Any:
    return APIClient(enforce_csrf_checks=True).post(
        "/api/v1/auth/addin/token", {"email": email, "password": password}, format="json"
    )


def bearer(user: User) -> APIClient:
    client = APIClient(enforce_csrf_checks=True)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AddinRefreshToken.for_user(user).access_token}")
    return client


# --- Token issue and refresh ---------------------------------------------------------------


def test_token_issue_returns_tokens_in_body_without_cookies_or_csrf(analyst: User) -> None:
    response = issue(analyst.email)
    assert response.status_code == 200
    body = response.json()
    assert body["expires_in"] == 600
    assert body["user"]["email"] == analyst.email and body["user"]["roles"] == ["analyst"]
    assert body["access"] and body["refresh"]
    assert not response.cookies
    assert response["Cache-Control"] == "no-store"
    event = AuditEvent.objects.get(action="auth.login", object_id=str(analyst.pk))
    assert event.data == {"client": "addin"}


def test_token_issue_bad_credentials_is_generic_401(analyst: User) -> None:
    response = issue(analyst.email, "wrong-password-123")
    assert response.status_code == 401
    error = response.json()["error"]
    assert error["code"] == "not_authenticated"
    assert error["message"] == "Email or password is incorrect."
    assert AuditEvent.objects.filter(action="auth.login_failed", data__client="addin").exists()


def addin_refresh(raw: str) -> Any:
    return APIClient(enforce_csrf_checks=True).post(
        "/api/v1/auth/addin/refresh", {"refresh": raw}, "json"
    )


def test_refresh_rotates(analyst: User) -> None:
    first = issue(analyst.email).json()
    response = addin_refresh(first["refresh"])
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access", "refresh", "expires_in"}
    assert body["refresh"] != first["refresh"]
    again = addin_refresh(body["refresh"])
    assert again.status_code == 200
    me = APIClient().get("/api/v1/auth/me", HTTP_AUTHORIZATION=f"Bearer {body['access']}")
    assert me.status_code == 200


def test_refresh_reuse_is_401_and_revokes_the_whole_chain(analyst: User) -> None:
    first = issue(analyst.email).json()
    second = addin_refresh(first["refresh"]).json()
    third = addin_refresh(second["refresh"]).json()
    web_session = str(RefreshToken.for_user(analyst))

    reuse = addin_refresh(first["refresh"])
    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "not_authenticated"
    assert not reuse.cookies
    # The newest add-in token and the user's web session are revoked as well.
    assert addin_refresh(third["refresh"]).status_code == 401
    client = APIClient(enforce_csrf_checks=True)
    client.cookies[REFRESH_COOKIE] = web_session
    token = csrf_token(client)
    assert client.post("/api/v1/auth/refresh", HTTP_X_CSRFTOKEN=token).status_code == 401

    # One event per replay; the first one revoked the live tokens, the later ones found none.
    first_jti = AddinRefreshToken(first["refresh"], verify=False)["jti"]
    events = AuditEvent.objects.filter(action="auth.refresh_reuse_detected").order_by("pk")
    assert [e.data["revoked"] for e in events] == [2, 0, 0]
    event = events[0]
    assert event.object_id == str(analyst.pk) and event.actor_id == analyst.pk
    assert event.data == {"jti": first_jti, "client": "addin", "revoked": 2}


def test_expired_refresh_token_does_not_revoke_anything(analyst: User) -> None:
    current = issue(analyst.email).json()
    expired = AddinRefreshToken.for_user(analyst)
    expired.blacklist()
    expired.set_exp(from_time=expired.current_time - timedelta(days=1))
    assert addin_refresh(str(expired)).status_code == 401
    assert not AuditEvent.objects.filter(action="auth.refresh_reuse_detected").exists()
    assert addin_refresh(current["refresh"]).status_code == 200


def test_refresh_rejects_cookie_refresh_tokens_and_garbage(analyst: User) -> None:
    client = APIClient()
    web_refresh = str(RefreshToken.for_user(analyst))
    for token in (web_refresh, "not-a-jwt"):
        response = client.post("/api/v1/auth/addin/refresh", {"refresh": token}, "json")
        assert response.status_code == 401, token


# --- Bearer on the API ------------------------------------------------------------------------


def test_bearer_works_on_me_and_summary(analyst: User) -> None:
    client = bearer(analyst)
    assert client.get("/api/v1/auth/me").json()["email"] == analyst.email
    built = completed_estimate(analyst)
    response = client.get(f"/api/v1/estimates/{built.estimate.pk}/summary")
    assert response.status_code == 200
    assert response.json()["current_revision"] == 1


def test_cookie_token_as_bearer_is_rejected(analyst: User) -> None:
    web_access = str(RefreshToken.for_user(analyst).access_token)
    response = APIClient().get("/api/v1/auth/me", HTTP_AUTHORIZATION=f"Bearer {web_access}")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


def test_addin_tokens_as_cookies_are_rejected(analyst: User) -> None:
    tokens = issue(analyst.email).json()
    client = APIClient()
    client.cookies[ACCESS_COOKIE] = tokens["access"]
    assert client.get("/api/v1/auth/me").status_code == 401
    client = APIClient()
    client.cookies[REFRESH_COOKIE] = tokens["refresh"]
    token = csrf_token(client)
    assert client.post("/api/v1/auth/refresh", HTTP_X_CSRFTOKEN=token).status_code == 401


def test_bearer_plus_access_cookie_is_401(
    analyst: User, client_for: Callable[[User | None], APIClient]
) -> None:
    client = client_for(analyst)  # valid tam_access cookie
    client.credentials(
        HTTP_AUTHORIZATION=f"Bearer {AddinRefreshToken.for_user(analyst).access_token}"
    )
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


def test_bearer_post_estimate_needs_no_csrf_and_is_idempotent(
    analyst: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_background(monkeypatch)
    industry_code()
    client = bearer(analyst)
    key = str(uuid.uuid4())
    body = {"question": "TAM for veterinary software in the US, 2026"}
    first = client.post("/api/v1/estimates", body, "json", HTTP_IDEMPOTENCY_KEY=key)
    assert first.status_code == 202, first.content[:300]
    second = client.post("/api/v1/estimates", body, "json", HTTP_IDEMPOTENCY_KEY=key)
    assert second.json()["id"] == first.json()["id"]


# --- CORS -------------------------------------------------------------------------------------


def _preflight(origin: str, path: str = "/api/v1/estimates") -> Any:
    return APIClient().options(
        path,
        HTTP_ORIGIN=origin,
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
        HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization,content-type,idempotency-key",
    )


def test_cors_preflight_allows_only_the_addin_origin(settings: Any, db: None) -> None:
    settings.CORS_ALLOWED_ORIGINS = [ADDIN_ORIGIN]
    ok = _preflight(ADDIN_ORIGIN)
    assert ok.status_code == 200
    assert ok["Access-Control-Allow-Origin"] == ADDIN_ORIGIN
    allowed = ok["Access-Control-Allow-Headers"].lower()
    assert "authorization" in allowed and "content-type" in allowed
    assert "Access-Control-Allow-Credentials" not in ok
    assert "Access-Control-Allow-Origin" not in _preflight("https://evil.example.com")
    # Only /api/v1/ is CORS-enabled.
    assert "Access-Control-Allow-Origin" not in _preflight(ADDIN_ORIGIN, "/health/live")


# --- GET /estimates/{id}/sources --------------------------------------------------------------


def test_sources_ordered_by_tier_then_use_and_limited(analyst: User) -> None:
    built = completed_estimate(analyst)  # built.fact: tier A, used by 1 node
    estimate = built.estimate
    source = DataSourceFactory.create(name="BLS")
    a_two = FactFactory.create(label="A used twice", tier="A", source=source)
    b_two = FactFactory.create(label="B used twice", tier="B")
    old_only = FactFactory.create(label="Old revision only", tier="A")
    for i in range(2):
        n = node(estimate, f"extra_{i}", "count", "10")
        CalcInput.objects.create(node=n, role="a", fact=a_two)
        CalcInput.objects.create(node=n, role="b", fact=b_two)
    old = node(estimate, "old", "count", "10", revision=0)
    CalcInput.objects.create(node=old, role="a", fact=old_only)

    client = bearer(analyst)
    url = f"/api/v1/estimates/{estimate.pk}/sources"
    rows = client.get(url).json()["results"]
    assert [r["label"] for r in rows] == ["A used twice", built.fact.label, "B used twice"]
    first = rows[0]
    assert first["fact_id"] == str(a_two.pk)
    assert first["source_name"] == "BLS" and first["source_url"] == a_two.source_url
    assert set(first) == {
        "fact_id", "label", "value", "unit", "currency", "period", "geography", "tier",
        "source_name", "source_url",
    }  # fmt: skip
    assert len(client.get(url, {"limit": 1}).json()["results"]) == 1
    assert client.get(url, {"limit": "x"}).status_code == 400


def test_sources_follow_estimate_visibility(make_user: Callable[..., User]) -> None:
    owner, other, admin = make_user("analyst"), make_user("analyst"), make_user("admin")
    built = completed_estimate(owner, confidentiality="confidential")
    url = f"/api/v1/estimates/{built.estimate.pk}/sources"
    assert bearer(other).get(url).status_code == 404
    assert bearer(admin).get(url).status_code == 200
    assert APIClient().get(url).status_code == 401
