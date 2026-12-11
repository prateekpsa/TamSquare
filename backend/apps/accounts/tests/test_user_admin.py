"""Admin user management: /api/v1/users (no self-registration; ADR AD-13)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from core.roles import roles_of
from tests.factories import PASSWORD
from tests.fixtures import csrf_token

pytestmark = pytest.mark.django_db

NEW = {
    "email": "New.Person@Example.com",
    "display_name": "New Person",
    "role": "analyst",
    "password": "a-long-unusual-password-77",
}


def call(client: APIClient, method: str, path: str, body: Any = None) -> Any:
    token = csrf_token(client)
    return getattr(client, method)(path, body, format="json", HTTP_X_CSRFTOKEN=token)


def test_admin_creates_user_who_can_then_sign_in(
    admin_user: User, client_for: Callable[[User | None], APIClient]
) -> None:
    response = call(client_for(admin_user), "post", "/api/v1/users", NEW)
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "New.Person@example.com" and body["role"] == "analyst"
    assert body["is_active"] and "password" not in body
    user = User.objects.get(pk=body["id"])
    assert roles_of(user) == ["analyst"] and not user.is_staff
    event = AuditEvent.objects.get(action="user.created", object_id=str(user.pk))
    assert event.actor_id == admin_user.pk and "password" not in str(event.data)
    login = call(
        APIClient(enforce_csrf_checks=True),
        "post",
        "/api/v1/auth/login",
        {"email": "new.person@example.com", "password": NEW["password"]},
    )
    assert login.status_code == 200


def test_create_rejects_duplicate_email_and_weak_password(
    admin_user: User, viewer: User, client_for: Callable[[User | None], APIClient]
) -> None:
    client = client_for(admin_user)
    dup = call(client, "post", "/api/v1/users", {**NEW, "email": viewer.email.upper()})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate"
    weak = call(client, "post", "/api/v1/users", {**NEW, "password": "short"})
    assert weak.status_code == 400
    assert "password" in weak.json()["error"]["details"]
    assert not User.objects.filter(email__iexact=NEW["email"]).exists()


def test_role_change_updates_group_staff_flag_and_audit(
    admin_user: User, viewer: User, client_for: Callable[[User | None], APIClient]
) -> None:
    client = client_for(admin_user)
    response = call(client, "patch", f"/api/v1/users/{viewer.pk}", {"role": "admin"})
    assert response.status_code == 200 and response.json()["role"] == "admin"
    viewer.refresh_from_db()
    assert viewer.is_staff and roles_of(User.objects.get(pk=viewer.pk)) == ["admin"]
    event = AuditEvent.objects.get(action="user.role_changed", object_id=str(viewer.pk))
    assert event.data == {"from": "viewer", "to": "admin"}
    call(client, "patch", f"/api/v1/users/{viewer.pk}", {"role": "viewer"})
    viewer.refresh_from_db()
    assert not viewer.is_staff and roles_of(User.objects.get(pk=viewer.pk)) == ["viewer"]


def test_admin_cannot_deactivate_or_demote_self(
    admin_user: User, make_user: Callable[..., User], client_for: Callable[[User | None], APIClient]
) -> None:
    make_user("admin")  # a second admin exists, so only the self rule can fire
    client = client_for(admin_user)
    for body in ({"is_active": False}, {"role": "analyst"}):
        response = call(client, "patch", f"/api/v1/users/{admin_user.pk}", body)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "invalid_state"
    admin_user.refresh_from_db()
    assert admin_user.is_active and roles_of(User.objects.get(pk=admin_user.pk)) == ["admin"]
    ok = call(client, "patch", f"/api/v1/users/{admin_user.pk}", {"display_name": "Renamed"})
    assert ok.status_code == 200 and ok.json()["display_name"] == "Renamed"


def test_last_active_admin_guard(
    admin_user: User,
    make_user: Callable[..., User],
    client_for: Callable[[User | None], APIClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Defence against two admins removing each other at once: the check re-counts under a lock."""
    other = make_user("admin")
    monkeypatch.setattr("apps.accounts.user_admin._other_active_admins", lambda _user: 0)
    response = call(
        client_for(admin_user), "patch", f"/api/v1/users/{other.pk}", {"is_active": False}
    )
    assert response.status_code == 409
    assert "at least one active admin" in response.json()["error"]["message"]
    other.refresh_from_db()
    assert other.is_active


def test_deactivation_signs_the_user_out_everywhere(
    admin_user: User, analyst: User, client_for: Callable[[User | None], APIClient]
) -> None:
    refresh = RefreshToken.for_user(analyst)
    response = call(
        client_for(admin_user), "patch", f"/api/v1/users/{analyst.pk}", {"is_active": False}
    )
    assert response.status_code == 200 and response.json()["is_active"] is False
    assert BlacklistedToken.objects.filter(token__jti=refresh["jti"]).exists()
    assert AuditEvent.objects.filter(action="user.deactivated", object_id=str(analyst.pk)).exists()
    stale = client_for(analyst)  # a still-valid access cookie
    assert stale.get("/api/v1/auth/me").status_code == 401
    login = call(
        APIClient(enforce_csrf_checks=True),
        "post",
        "/api/v1/auth/login",
        {"email": analyst.email, "password": PASSWORD},
    )
    assert login.status_code == 401
    back = call(client_for(admin_user), "patch", f"/api/v1/users/{analyst.pk}", {"is_active": True})
    assert back.json()["is_active"] is True
    assert AuditEvent.objects.filter(action="user.activated", object_id=str(analyst.pk)).exists()


def test_list_filters_and_pagination(
    admin_user: User, make_user: Callable[..., User], client_for: Callable[[User | None], APIClient]
) -> None:
    make_user("analyst", display_name="Zed Zimmer")
    inactive = make_user("viewer", display_name="Old Timer")
    inactive.is_active = False
    inactive.save()
    client = client_for(admin_user)

    def results(query: str) -> list[dict[str, Any]]:
        response = client.get(f"/api/v1/users{query}")
        assert response.status_code == 200
        return list(response.json()["results"])

    assert len(results("")) == 3
    assert [u["display_name"] for u in results("?q=zimmer")] == ["Zed Zimmer"]
    assert [u["role"] for u in results("?role=analyst")] == ["analyst"]
    assert [u["display_name"] for u in results("?active=false")] == ["Old Timer"]
    assert len(results("?active=true")) == 2
    page = client.get("/api/v1/users?page_size=2").json()
    assert len(page["results"]) == 2 and page["next_cursor"]
    assert client.get("/api/v1/users?role=nope").status_code == 400


@pytest.mark.parametrize("role", ["viewer", "analyst"])
def test_non_admins_are_refused(
    role: str, make_user: Callable[..., User], client_for: Callable[[User | None], APIClient]
) -> None:
    client = client_for(make_user(role))
    target = make_user("viewer")
    assert client.get("/api/v1/users").status_code == 403
    assert call(client, "post", "/api/v1/users", NEW).status_code == 403
    assert call(client, "patch", f"/api/v1/users/{target.pk}", {"role": "admin"}).status_code == 403
    assert roles_of(User.objects.get(pk=target.pk)) == ["viewer"]
