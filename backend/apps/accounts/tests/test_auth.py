"""Local sign-in with JWT cookies, refresh rotation, logout and CSRF (security.md §4)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import jwt
import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.auth.bearer import AddinRefreshToken
from apps.accounts.auth.cookies import ACCESS_COOKIE, REFRESH_COOKIE
from apps.accounts.models import User
from apps.audit.models import AuditEvent
from tests.factories import PASSWORD
from tests.fixtures import csrf_token

pytestmark = pytest.mark.django_db


def login(client: APIClient, email: str, password: str = PASSWORD) -> Any:
    token = csrf_token(client)
    return client.post(
        "/api/v1/auth/login",
        {"email": email, "password": password},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )


def test_login_sets_httponly_cookies_and_returns_me(analyst: User) -> None:
    client = APIClient(enforce_csrf_checks=True)
    response = login(client, analyst.email)
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == analyst.email
    assert body["roles"] == ["analyst"]
    assert "estimate.create" in body["permissions"]
    access, refresh = response.cookies[ACCESS_COOKIE], response.cookies[REFRESH_COOKIE]
    assert access["httponly"] and refresh["httponly"]
    assert access["samesite"] == "Lax" and refresh["samesite"] == "Strict"
    assert refresh["path"] == "/api/v1/auth/"
    assert "access" not in body and "refresh" not in body  # tokens never in the body
    assert AuditEvent.objects.filter(action="auth.login", object_id=str(analyst.pk)).exists()


def test_login_email_is_case_insensitive(analyst: User) -> None:
    response = login(APIClient(enforce_csrf_checks=True), analyst.email.upper())
    assert response.status_code == 200


def test_wrong_password_is_generic_401(analyst: User) -> None:
    response = login(APIClient(enforce_csrf_checks=True), analyst.email, "wrong-password-123")
    assert response.status_code == 401
    error = response.json()["error"]
    assert error["code"] == "not_authenticated"
    assert error["message"] == "Email or password is incorrect."
    assert AuditEvent.objects.filter(action="auth.login_failed").exists()


def test_unknown_email_gets_the_same_answer(db: None) -> None:
    response = login(APIClient(enforce_csrf_checks=True), "nobody@example.com", "whatever-123456")
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Email or password is incorrect."


def test_inactive_user_cannot_sign_in(make_user: Callable[..., User]) -> None:
    user = make_user("analyst", is_active=False)
    assert login(APIClient(enforce_csrf_checks=True), user.email).status_code == 401


def test_login_without_csrf_token_is_rejected(analyst: User) -> None:
    client = APIClient(enforce_csrf_checks=True)
    response = client.post(
        "/api/v1/auth/login", {"email": analyst.email, "password": PASSWORD}, format="json"
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


def test_me_requires_sign_in(db: None) -> None:
    response = APIClient().get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"
    assert response["X-Request-ID"]


def test_me_after_login(analyst: User) -> None:
    client = APIClient(enforce_csrf_checks=True)
    login(client, analyst.email)
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 200
    assert response.json()["id"] == str(analyst.pk)


def test_refresh_rotates_and_old_refresh_token_is_dead(analyst: User) -> None:
    client = APIClient(enforce_csrf_checks=True)
    login(client, analyst.email)
    old_refresh = client.cookies[REFRESH_COOKIE].value
    token = client.cookies["csrftoken"].value
    response = client.post("/api/v1/auth/refresh", HTTP_X_CSRFTOKEN=token)
    assert response.status_code == 204
    new_refresh = response.cookies[REFRESH_COOKIE].value
    assert new_refresh != old_refresh
    # Replaying the rotated-out token fails (blacklisted after rotation).
    replay = APIClient(enforce_csrf_checks=True)
    replay_csrf = csrf_token(replay)
    replay.cookies[REFRESH_COOKIE] = old_refresh
    response = replay.post("/api/v1/auth/refresh", HTTP_X_CSRFTOKEN=replay_csrf)
    assert response.status_code == 401


def _refresh_with(raw: str) -> Any:
    """POST /auth/refresh from a fresh client holding only the given refresh cookie."""
    client = APIClient(enforce_csrf_checks=True)
    token = csrf_token(client)
    client.cookies[REFRESH_COOKIE] = raw
    return client.post("/api/v1/auth/refresh", HTTP_X_CSRFTOKEN=token)


def test_refresh_reuse_revokes_every_refresh_token_of_the_user(
    analyst: User, make_user: Callable[..., User]
) -> None:
    client = APIClient(enforce_csrf_checks=True)
    login(client, analyst.email)
    stolen = client.cookies[REFRESH_COOKIE].value
    stolen_jti = RefreshToken(stolen)["jti"]  # type: ignore[arg-type]
    token = client.cookies["csrftoken"].value
    assert client.post("/api/v1/auth/refresh", HTTP_X_CSRFTOKEN=token).status_code == 204
    newest = client.cookies[REFRESH_COOKIE].value
    addin_refresh = str(AddinRefreshToken.for_user(analyst))  # the same user's add-in session
    bystander = make_user("analyst")
    other_session = str(RefreshToken.for_user(bystander))

    replay = _refresh_with(stolen)
    assert replay.status_code == 401
    assert replay.json()["error"] | {"request_id": None} == {
        "code": "not_authenticated",
        "message": "Your session has ended. Sign in again.",
        "request_id": None,
    }
    assert replay.cookies[ACCESS_COOKIE].value == ""
    assert replay.cookies[REFRESH_COOKIE].value == ""
    assert replay.cookies[REFRESH_COOKIE]["path"] == "/api/v1/auth/"

    # The newest token in the chain is dead too, and so is the user's add-in session.
    assert _refresh_with(newest).status_code == 401
    addin = APIClient().post("/api/v1/auth/addin/refresh", {"refresh": addin_refresh}, "json")
    assert addin.status_code == 401
    # Other users are not affected.
    assert _refresh_with(other_session).status_code == 204

    event = AuditEvent.objects.get(action="auth.refresh_reuse_detected", data__jti=stolen_jti)
    assert event.object_type == "user" and event.object_id == str(analyst.pk)
    assert event.actor_id == analyst.pk
    assert event.data == {"jti": stolen_jti, "client": "web", "revoked": 2}
    assert stolen not in str(event.data)


def test_expired_or_forged_refresh_token_does_not_revoke_anything(analyst: User) -> None:
    client = APIClient(enforce_csrf_checks=True)
    login(client, analyst.email)
    expired = RefreshToken.for_user(analyst)
    expired.blacklist()  # even an expired token that was rotated out proves nothing
    expired.set_exp(from_time=expired.current_time - timedelta(days=1))
    blacklisted = RefreshToken.for_user(analyst)
    blacklisted.blacklist()
    forged = jwt.encode(blacklisted.payload, "not-the-signing-key-0123456789abcdef", "HS256")
    for raw in (str(expired), forged, "not-a-jwt"):
        response = _refresh_with(raw)
        assert response.status_code == 401, raw
        assert REFRESH_COOKIE not in response.cookies
    assert not AuditEvent.objects.filter(action="auth.refresh_reuse_detected").exists()
    token = client.cookies["csrftoken"].value
    assert client.post("/api/v1/auth/refresh", HTTP_X_CSRFTOKEN=token).status_code == 204


def test_refresh_without_cookie_is_401(db: None) -> None:
    client = APIClient(enforce_csrf_checks=True)
    token = csrf_token(client)
    assert client.post("/api/v1/auth/refresh", HTTP_X_CSRFTOKEN=token).status_code == 401


def test_logout_blacklists_refresh_and_clears_cookies(analyst: User) -> None:
    client = APIClient(enforce_csrf_checks=True)
    login(client, analyst.email)
    refresh = client.cookies[REFRESH_COOKIE].value
    token = client.cookies["csrftoken"].value
    response = client.post("/api/v1/auth/logout", HTTP_X_CSRFTOKEN=token)
    assert response.status_code == 204
    assert response.cookies[ACCESS_COOKIE].value == ""
    again = APIClient(enforce_csrf_checks=True)
    again_csrf = csrf_token(again)
    again.cookies[REFRESH_COOKIE] = refresh
    assert again.post("/api/v1/auth/refresh", HTTP_X_CSRFTOKEN=again_csrf).status_code == 401


def test_logout_audit_event_names_the_user_as_actor(analyst: User) -> None:
    client = APIClient(enforce_csrf_checks=True)
    login(client, analyst.email)
    token = client.cookies["csrftoken"].value
    assert client.post("/api/v1/auth/logout", HTTP_X_CSRFTOKEN=token).status_code == 204
    event = AuditEvent.objects.filter(action="auth.logout").latest("occurred_at")
    assert event.object_id == str(analyst.pk)
    assert event.actor_id == analyst.pk


def test_cookie_authenticated_unsafe_request_needs_csrf(
    admin_user: User, client_for: Callable[[User | None], APIClient]
) -> None:
    client = client_for(admin_user)
    response = client.patch("/api/v1/sources/bea", {"enabled": False}, format="json")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


def test_expired_or_garbage_access_cookie_is_anonymous(db: None) -> None:
    client = APIClient()
    client.cookies[ACCESS_COOKIE] = "not-a-jwt"
    assert client.get("/api/v1/auth/me").status_code == 401


def test_auth_endpoints_are_throttled_per_ip(settings: object, analyst: User) -> None:
    from rest_framework.settings import api_settings

    rates: dict[str, Any] = dict(api_settings.DEFAULT_THROTTLE_RATES)
    rates["auth"] = "3/minute"
    from core.throttles import AuthIPThrottle

    original = AuthIPThrottle.THROTTLE_RATES
    AuthIPThrottle.THROTTLE_RATES = rates
    try:
        client = APIClient()
        codes = [client.get("/api/v1/auth/csrf").status_code for _ in range(4)]
    finally:
        AuthIPThrottle.THROTTLE_RATES = original
    assert codes[:3] == [204, 204, 204]
    assert codes[3] == 429
