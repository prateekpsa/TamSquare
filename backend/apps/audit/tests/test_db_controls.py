"""Database controls on the audit log: role privileges, retention job, ip_hash format."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from importlib import import_module
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.db_roles import apply_app_role
from apps.audit.models import AuditEvent
from apps.audit.services import hash_ip, record_event

pytestmark = pytest.mark.django_db

# Created inside the test transaction, so it disappears when the test rolls back.
PROBE_ROLE = "tamsquare_app_probe"


def _permission_denied(sql: str, params: list[int] | None = None) -> str:
    with (
        pytest.raises(DatabaseError) as info,
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute(sql, params)
    return str(info.value)


@pytest.fixture
def as_app_role() -> Iterator[None]:
    """Create the role with the production grants (app_role.sql), then act as it."""
    apply_app_role(PROBE_ROLE, using="default")
    with connection.cursor() as cursor:
        cursor.execute(f'SET LOCAL ROLE "{PROBE_ROLE}"')
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("RESET ROLE")


def test_app_role_can_insert_and_read_audit_but_not_change_it(
    admin_user: User, as_app_role: None
) -> None:
    event = record_event("test.event", "user", str(admin_user.pk), actor=admin_user)
    assert AuditEvent.objects.filter(pk=event.pk).exists()

    # Privilege errors, raised before the append-only trigger would run.
    for sql, params in (
        ("UPDATE audit_auditevent SET action = 'x' WHERE id = %s", [event.pk]),
        ("DELETE FROM audit_auditevent WHERE id = %s", [event.pk]),
        ("TRUNCATE audit_auditevent", None),
    ):
        assert "permission denied for table audit_auditevent" in _permission_denied(sql, params)
    assert "permission denied for schema public" in _permission_denied(
        "CREATE TABLE app_role_ddl_probe (id int)"
    )


def test_app_role_can_update_ordinary_tables(admin_user: User, as_app_role: None) -> None:
    assert User.objects.filter(pk=admin_user.pk).update(display_name="Renamed") == 1
    assert User.objects.get(pk=admin_user.pk).display_name == "Renamed"


def test_migration_restricts_existing_app_role() -> None:
    apply_app_role(PROBE_ROLE, using="default")
    with connection.cursor() as cursor:
        cursor.execute(f'GRANT UPDATE, DELETE, TRUNCATE ON audit_auditevent TO "{PROBE_ROLE}"')
    migration = import_module("apps.audit.migrations.0003_app_role_and_ip_hash_check")

    with override_settings(DATABASE_APP_ROLE=PROBE_ROLE):
        migration.restrict_app_role(None, SimpleNamespace(connection=connection))
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT has_table_privilege(%s, 'audit_auditevent', 'UPDATE'),"
            " has_table_privilege(%s, 'audit_auditevent', 'DELETE'),"
            " has_table_privilege(%s, 'audit_auditevent', 'TRUNCATE'),"
            " has_table_privilege(%s, 'audit_auditevent', 'INSERT')",
            [PROBE_ROLE] * 4,
        )
        assert cursor.fetchone() == (False, False, False, True)


def _event_at(age_days: int) -> AuditEvent:
    return AuditEvent.objects.create(
        action="test.old",
        object_type="test",
        object_id=str(age_days),
        occurred_at=timezone.now() - timedelta(days=age_days),
    )


def test_prune_deletes_only_rows_past_retention() -> None:
    old, recent = _event_at(800), _event_at(700)
    out = StringIO()
    call_command("prune_audit_events", stdout=out)
    assert "Deleted 1 audit events" in out.getvalue()
    assert not AuditEvent.objects.filter(pk=old.pk).exists()
    assert AuditEvent.objects.filter(pk=recent.pk).exists()
    pruned = AuditEvent.objects.get(action="audit.pruned")
    assert pruned.data == {"deleted": 1, "retention_days": 730}
    # The prune window is closed again: the trigger blocks further deletes.
    with pytest.raises(DatabaseError), transaction.atomic():
        AuditEvent.objects.filter(pk=recent.pk).delete()


def test_prune_dry_run_deletes_nothing() -> None:
    old = _event_at(800)
    out = StringIO()
    call_command("prune_audit_events", "--dry-run", stdout=out)
    assert "Would delete 1 audit events" in out.getvalue()
    assert AuditEvent.objects.filter(pk=old.pk).exists()
    assert not AuditEvent.objects.filter(action="audit.pruned").exists()


@pytest.mark.parametrize("days", [30, 729])
def test_prune_refuses_retention_shorter_than_trigger(days: int) -> None:
    with override_settings(AUDIT_RETENTION_DAYS=days), pytest.raises(CommandError):
        call_command("prune_audit_events")


@pytest.mark.parametrize("value", ["abc", "A" * 64, "g" * 64, "a" * 63])
def test_ip_hash_check_rejects_bad_values(value: str) -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        AuditEvent.objects.create(action="t", object_type="t", object_id="1", ip_hash=value)


def test_ip_hash_check_accepts_hash_and_null() -> None:
    AuditEvent.objects.create(action="t", object_type="t", object_id="1", ip_hash=None)
    AuditEvent.objects.create(
        action="t", object_type="t", object_id="2", ip_hash=hash_ip("203.0.113.7")
    )
