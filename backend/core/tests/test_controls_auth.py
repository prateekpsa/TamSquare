"""Sign-in throttles, the admin site and role-change audit (security.md §3.6, §4.1, §10, §13)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from django.contrib.auth.models import Group
from django.test import Client, RequestFactory
from django.urls import reverse
from rest_framework.settings import api_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.audit.services import _client_ip
from core.admin_site import AdminLoginThrottle
from core.throttles import AuthIPThrottle
from tests.factories import PASSWORD

pytestmark = pytest.mark.django_db


@pytest.fixture
def tight_auth_rates() -> Iterator[None]:
    rates: dict[str, Any] = dict(api_settings.DEFAULT_THROTTLE_RATES)
    rates.update({"auth": "3/minute", "admin_login": "3/minute"})
    originals = AuthIPThrottle.THROTTLE_RATES, AdminLoginThrottle.THROTTLE_RATES
    AuthIPThrottle.THROTTLE_RATES = AdminLoginThrottle.THROTTLE_RATES = rates
    yield
    AuthIPThrottle.THROTTLE_RATES, AdminLoginThrottle.THROTTLE_RATES = originals


def _use_proxies(settings: Any, count: int) -> None:
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": count}


def test_forged_forwarded_for_does_not_escape_auth_throttle(
    settings: Any, tight_auth_rates: None
) -> None:
    _use_proxies(settings, 0)
    client = APIClient()
    codes = [
        client.get("/api/v1/auth/csrf", HTTP_X_FORWARDED_FOR=f"198.51.100.{i}").status_code
        for i in range(4)
    ]
    assert codes == [204, 204, 204, 429]


def test_behind_one_proxy_only_the_proxy_appended_address_counts(
    settings: Any, tight_auth_rates: None
) -> None:
    _use_proxies(settings, 1)
    client = APIClient()
    codes = [
        client.get(
            "/api/v1/auth/csrf", HTTP_X_FORWARDED_FOR=f"198.51.100.{i}, 203.0.113.7"
        ).status_code
        for i in range(4)
    ]
    assert codes == [204, 204, 204, 429]


def test_audit_ip_uses_the_proxy_appended_address(settings: Any) -> None:
    settings.TRUST_X_FORWARDED_FOR = True
    request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="6.6.6.6, 203.0.113.9")
    assert _client_ip(request) == "203.0.113.9"


def _admin_login(client: Client, email: str, password: str) -> Any:
    return client.post(reverse("admin:login"), {"username": email, "password": password})


def test_admin_login_is_throttled_and_audited(admin_user: User, tight_auth_rates: None) -> None:
    client = Client()
    codes = [
        _admin_login(client, admin_user.email, "wrong-password-123").status_code for _ in range(4)
    ]
    assert codes == [200, 200, 200, 429]
    failed = AuditEvent.objects.filter(action="auth.login_failed", data__via="admin")
    assert failed.count() == 3


def test_admin_requires_the_admin_role_not_just_staff(
    make_user: Callable[..., User], admin_user: User
) -> None:
    staff_analyst = make_user("analyst", is_staff=True)
    refused = _admin_login(Client(), staff_analyst.email, PASSWORD)
    assert refused.status_code == 200  # form error, no session
    forced = Client()
    forced.force_login(staff_analyst)
    assert forced.get(reverse("admin:index")).status_code == 302  # sent to the login page

    accepted = _admin_login(Client(), admin_user.email, PASSWORD)
    assert accepted.status_code == 302
    assert AuditEvent.objects.filter(
        action="auth.login", object_id=str(admin_user.pk), data__via="admin"
    ).exists()


def test_role_change_in_admin_is_audited(make_user: Callable[..., User], admin_user: User) -> None:
    target = make_user("viewer")
    admin_group, _ = Group.objects.get_or_create(name="admin")
    admin_user.is_superuser = True  # Django model permissions for the user admin
    admin_user.save(update_fields=["is_superuser"])
    client = Client()
    client.force_login(admin_user)
    response = client.post(
        reverse("admin:accounts_user_change", args=[target.pk]),
        {
            "email": target.email,
            "display_name": target.display_name,
            "is_active": "on",
            "groups": [admin_group.pk],
        },
    )
    assert response.status_code == 302, response.content[:500]
    event = AuditEvent.objects.get(action="user.role_changed", object_id=str(target.pk))
    assert event.actor == admin_user
    assert event.data["old"]["roles"] == ["viewer"]
    assert event.data["new"]["roles"] == ["admin"]
