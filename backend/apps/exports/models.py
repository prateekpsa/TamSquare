"""Export files (database_schema.md §3.6). Builders and endpoints arrive in Phase 3."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from core.models import UUIDModel, choices_check


class ExportFormat(models.TextChoices):
    XLSX = "xlsx"
    PDF = "pdf"
    PROV_JSON = "prov_json"


class ExportStatus(models.TextChoices):
    QUEUED = "queued"
    RUNNING = "running"
    READY = "ready"
    FAILED = "failed"
    EXPIRED = "expired"


class ExportFile(UUIDModel):
    estimate = models.ForeignKey(
        "estimates.Estimate", on_delete=models.CASCADE, related_name="exports"
    )
    revision = models.IntegerField()
    format = models.CharField(max_length=20, choices=ExportFormat.choices)
    status = models.CharField(max_length=20, choices=ExportStatus.choices)
    storage_key = models.CharField(max_length=500, null=True, blank=True)
    byte_size = models.BigIntegerField(null=True, blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="exports"
    )
    expires_at = models.DateTimeField()

    class Meta:
        constraints = [
            choices_check("format", ExportFormat, "exportfile_format_valid"),
            choices_check("status", ExportStatus, "exportfile_status_valid"),
            models.CheckConstraint(
                condition=~Q(status="ready") | Q(storage_key__isnull=False),
                name="exportfile_ready_has_key",
            ),
        ]
        indexes = [
            models.Index(fields=["estimate", "-created_at"], name="exportfile_estimate_idx"),
        ]
