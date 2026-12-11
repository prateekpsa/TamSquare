"""Data sources, datasets and raw response snapshots (database_schema.md §3.3)."""

from __future__ import annotations

import uuid

from django.db import models

from core.models import Tier, TimeStampedModel, choices_check, sha256_hex_check


class HealthStatus(models.TextChoices):
    OK = "ok"
    DEGRADED = "degraded"
    DOWN = "down"


class DataSource(TimeStampedModel):
    id = models.BigAutoField(primary_key=True)
    slug = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=200)
    publisher = models.CharField(max_length=200)
    default_tier = models.CharField(max_length=1, choices=Tier.choices)
    licence_name = models.CharField(max_length=200)
    licence_url = models.URLField(max_length=2048, null=True, blank=True)
    attribution_text = models.CharField(max_length=500, default="", blank=True)
    base_url = models.CharField(max_length=2048)
    # Name of the environment variable holding the key; the key itself is never stored.
    api_key_env_var = models.CharField(max_length=100, null=True, blank=True)
    rate_limit_per_second = models.DecimalField(
        max_digits=8, decimal_places=3, null=True, blank=True
    )
    rate_limit_per_day = models.IntegerField(null=True, blank=True)
    enabled = models.BooleanField(default=True)
    last_health_check_at = models.DateTimeField(null=True, blank=True)
    last_health_status = models.CharField(
        max_length=20, choices=HealthStatus.choices, null=True, blank=True
    )

    class Meta:
        ordering = ("slug",)
        constraints = [
            choices_check("default_tier", Tier, "datasource_tier_valid"),
            models.CheckConstraint(
                condition=models.Q(last_health_status__isnull=True)
                | models.Q(last_health_status__in=HealthStatus.values),
                name="datasource_health_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.slug


class Frequency(models.TextChoices):
    ANNUAL = "A"
    QUARTERLY = "Q"
    MONTHLY = "M"
    IRREGULAR = "irregular"


class Dataset(TimeStampedModel):
    id = models.BigAutoField(primary_key=True)
    source = models.ForeignKey(DataSource, on_delete=models.PROTECT, related_name="datasets")
    external_id = models.CharField(max_length=200)
    title = models.CharField(max_length=500)
    frequency = models.CharField(max_length=10, choices=Frequency.choices)
    latest_period = models.CharField(max_length=20, null=True, blank=True)
    latest_release_date = models.DateField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["source", "external_id"], name="dataset_source_ext_uniq"
            ),
            choices_check("frequency", Frequency, "dataset_frequency_valid"),
        ]

    def __str__(self) -> str:
        return f"{self.source.slug}:{self.external_id}"


class RawSnapshot(TimeStampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source = models.ForeignKey(DataSource, on_delete=models.PROTECT, related_name="snapshots")
    dataset = models.ForeignKey(
        Dataset, null=True, blank=True, on_delete=models.PROTECT, related_name="snapshots"
    )
    request_url_redacted = models.CharField(max_length=4096)
    request_params = models.JSONField(default=dict)
    http_status = models.SmallIntegerField()
    content_type = models.CharField(max_length=100)
    content_sha256 = models.CharField(max_length=64)
    byte_size = models.BigIntegerField()
    storage_key = models.CharField(max_length=500)
    retrieved_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["source", "content_sha256"], name="snapshot_source_sha_uniq"
            ),
            models.CheckConstraint(condition=models.Q(byte_size__gte=0), name="snapshot_size_ok"),
            sha256_hex_check("content_sha256", "snapshot_sha256_hex"),
        ]
        indexes = [
            models.Index(fields=["source", "-retrieved_at"], name="snapshot_source_time_idx"),
        ]
