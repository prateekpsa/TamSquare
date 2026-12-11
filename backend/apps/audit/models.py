"""Append-only audit log (database_schema.md §3.8, security.md §10).

Two independent database controls keep it append-only:

1. Privileges. At runtime the app connects as a least-privilege role (`tamsquare_app`,
   created by infra/postgres/app_role.sql via `manage.py setup_db_roles`) that has only SELECT
   and INSERT on this table; migration 0003 re-revokes UPDATE/DELETE/TRUNCATE whenever the
   role exists. Only the owner role (migrations, retention job) has more.
2. A trigger (migration 0002) blocks UPDATE and TRUNCATE for every role, the owner included,
   and allows DELETE only for rows older than 730 days inside a transaction that sets
   `tamsquare.audit_prune = 'on'` (the `prune_audit_events` command).

Where no separate role is configured (single DATABASE_URL, as in CI), the trigger alone applies.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q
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
        constraints = [
            # services.hash_ip(): HMAC-SHA256 hexdigest, never a raw address.
            models.CheckConstraint(
                condition=Q(ip_hash__isnull=True) | Q(ip_hash__regex=r"^[0-9a-f]{64}$"),
                name="audit_ip_hash_sha256_hex",
            ),
        ]
        ordering = ("-occurred_at",)

    def __str__(self) -> str:
        return f"{self.action} {self.object_type}:{self.object_id}"
