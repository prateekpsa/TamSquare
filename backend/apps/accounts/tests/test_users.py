from __future__ import annotations

import pytest
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction

from apps.accounts.models import User
from core.roles import roles_of

pytestmark = pytest.mark.django_db


def test_roles_exist_after_migration() -> None:
    from django.contrib.auth.models import Group

    assert set(Group.objects.values_list("name", flat=True)) >= {"viewer", "analyst", "admin"}


def test_new_user_defaults_to_viewer() -> None:
    user = User.objects.create_user("new@example.com", "a-long-password-123")
    assert roles_of(user) == ["viewer"]


def test_sso_style_user_has_unusable_password() -> None:
    user = User.objects.create_user("sso@example.com")
    assert not user.has_usable_password()


def test_email_unique_ignoring_case() -> None:
    User.objects.create_user("Case@Example.com", "a-long-password-123")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user("case@example.com", "a-long-password-123")


def test_create_local_user_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAMSQUARE_NEW_USER_PASSWORD", "another-long-password-42")
    call_command("create_local_user", "--email", "lead@example.com", "--role", "admin")
    user = User.objects.get(email="lead@example.com")
    assert roles_of(user) == ["admin"]
    assert user.is_staff
    assert user.check_password("another-long-password-42")


def test_create_local_user_rejects_weak_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAMSQUARE_NEW_USER_PASSWORD", "short")
    with pytest.raises(CommandError):
        call_command("create_local_user", "--email", "weak@example.com")
