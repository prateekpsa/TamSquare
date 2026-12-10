"""Append-only audit log (database_schema.md §3.8, security.md §10).

UPDATE and TRUNCATE are blocked by a database trigger (migration 0002); DELETE is allowed only
for the retention job, inside a transaction that sets `tamsquare.audit_prune = 'on'`, and only
for rows older than the retention period. In staging and production the application role also
lacks UPDATE/DELETE on this table (infra/postgres/app_role.sql).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models.functions import Now


class AuditEvent(models.Model):
    id = models.BigAutoField(primary_key=True)
    occurred_at = models.DateTimeField(db_default=Now())
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="audit_events",
    )
    action = models.CharField(max_length=60)
    object_type = models.CharField(max_length=60)
    object_id = models.CharField(max_length=64)
    request_id = models.UUIDField(null=True, blank=True)
    ip_hash = models.CharField(max_length=64, null=True, blank=True)
    data = models.JSONField(default=dict)

    class Meta:
        indexes = [
            models.Index(
                fields=["object_type", "object_id", "-occurred_at"], name="audit_object_idx"
            ),
            models.Index(fields=["actor", "-occurred_at"], name="audit_actor_idx"),
        ]
        ordering = ("-occurred_at",)

    def __str__(self) -> str:
        return f"{self.action} {self.object_type}:{self.object_id}"
