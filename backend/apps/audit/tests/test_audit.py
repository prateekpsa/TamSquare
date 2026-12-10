"""The audit log is append-only at the database level and readable only by admins."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from django.db import DatabaseError, connection, transaction
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.audit.services import record_event

pytestmark = pytest.mark.django_db


def test_events_cannot_be_updated_or_deleted(admin_user: User) -> None:
    event = record_event("test.event", "user", str(admin_user.pk), actor=admin_user)
    with pytest.raises(DatabaseError), transaction.atomic():
        AuditEvent.objects.filter(pk=event.pk).update(action="tampered")
    with pytest.raises(DatabaseError), transaction.atomic():
        AuditEvent.objects.filter(pk=event.pk).delete()
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("TRUNCATE audit_auditevent")
    assert AuditEvent.objects.get(pk=event.pk).action == "test.event"


def test_event_data_is_scrubbed(admin_user: User) -> None:
    event = record_event(
        "test.event", "user", "x", actor=admin_user, data={"password": "hunter2", "ok": 1}
    )
    assert event.data == {"password": "[REDACTED]", "ok": 1}


def test_only_admins_can_list_events(
    analyst: User, admin_user: User, client_for: Callable[[User | None], APIClient]
) -> None:
    record_event("test.event", "user", "x", actor=admin_user)
    assert client_for(analyst).get("/api/v1/audit-events").status_code == 403
    response = client_for(admin_user).get("/api/v1/audit-events?action=test.event")
    assert response.status_code == 200
    assert [e["action"] for e in response.json()["results"]] == ["test.event"]
