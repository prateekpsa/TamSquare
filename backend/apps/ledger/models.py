"""Fact ledger: published reports, facts, assumptions (database_schema.md §3.4).

Every number shown to a user is a Fact, an Assumption or a CalcNode (architecture.md §2).
Facts are superseded, never edited or deleted.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from core.models import (
    FactUnit,
    Tier,
    UUIDModel,
    choices_check,
    currency_check,
    currency_field,
    decimal_field,
    nullable_choices_check,
    ordered_range_check,
    sha256_hex_check,
)


class ExtractionMethod(models.TextChoices):
    API_FIELD = "api_field"
    QUOTED_TEXT = "quoted_text"
    MANUAL_ENTRY = "manual_entry"


class FactStatus(models.TextChoices):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    REJECTED = "rejected"


class PriceBasis(models.TextChoices):
    NOMINAL = "nominal"
    REAL = "real"


class AssumptionOrigin(models.TextChoices):
    DEFAULT = "default"
    AGENT = "agent"
    USER = "user"


class PublishedReport(UUIDModel):
    publisher = models.CharField(max_length=200)
    title = models.CharField(max_length=500)
    publication_date = models.DateField(null=True, blank=True)
    url = models.URLField(max_length=2048, unique=True)
    method_disclosed = models.BooleanField()
    method_notes = models.TextField(default="", blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="published_reports",
    )

    def __str__(self) -> str:
        return f"{self.publisher}: {self.title}"


class Fact(UUIDModel):
    natural_key_sha256 = models.CharField(max_length=64, unique=True)
    label = models.CharField(max_length=300)
    value = decimal_field()
    unit = models.CharField(max_length=20, choices=FactUnit.choices)
    currency = currency_field(null=True, blank=True)
    price_basis = models.CharField(max_length=20, choices=PriceBasis.choices, null=True, blank=True)
    period_label = models.CharField(max_length=20)
    period_start = models.DateField()
    period_end = models.DateField()
    geography = models.CharField(max_length=10)
    industry_code = models.ForeignKey(
        "taxonomy.IndustryCode",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="facts",
    )
    source = models.ForeignKey("sources.DataSource", on_delete=models.PROTECT, related_name="facts")
    dataset = models.ForeignKey(
        "sources.Dataset", null=True, blank=True, on_delete=models.PROTECT, related_name="facts"
    )
    series_id = models.CharField(max_length=200, default="", blank=True)
    snapshot = models.ForeignKey(
        "sources.RawSnapshot", null=True, blank=True, on_delete=models.PROTECT, related_name="facts"
    )
    report = models.ForeignKey(
        PublishedReport, null=True, blank=True, on_delete=models.PROTECT, related_name="facts"
    )
    extraction_method = models.CharField(max_length=20, choices=ExtractionMethod.choices)
    extraction_path = models.CharField(max_length=500, null=True, blank=True)
    quote = models.TextField(null=True, blank=True)
    page_ref = models.CharField(max_length=50, null=True, blank=True)
    source_url = models.URLField(max_length=2048)
    tier = models.CharField(max_length=1, choices=Tier.choices)
    release_date = models.DateField(null=True, blank=True)
    retrieved_at = models.DateTimeField()
    status = models.CharField(max_length=20, choices=FactStatus.choices, default=FactStatus.ACTIVE)
    superseded_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="supersedes"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="facts_created",
    )

    class Meta:
        constraints = [
            choices_check("unit", FactUnit, "fact_unit_valid"),
            choices_check("tier", Tier, "fact_tier_valid"),
            choices_check("extraction_method", ExtractionMethod, "fact_extraction_valid"),
            choices_check("status", FactStatus, "fact_status_valid"),
            nullable_choices_check("price_basis", PriceBasis, "fact_price_basis_valid"),
            sha256_hex_check("natural_key_sha256", "fact_natural_key_hex"),
            currency_check("currency", "fact_currency_iso"),
            models.CheckConstraint(
                condition=~Q(unit="money") | Q(currency__isnull=False),
                name="fact_money_has_currency",
            ),
            models.CheckConstraint(
                condition=Q(period_end__gte=models.F("period_start")), name="fact_period_ordered"
            ),
            models.CheckConstraint(
                condition=~Q(extraction_method="api_field")
                | (Q(snapshot__isnull=False) & Q(extraction_path__isnull=False)),
                name="fact_api_field_has_snapshot",
            ),
            models.CheckConstraint(
                condition=~Q(extraction_method="quoted_text")
                | (Q(quote__isnull=False) & ~Q(quote="")),
                name="fact_quoted_text_has_quote",
            ),
            models.CheckConstraint(
                condition=~Q(extraction_method="manual_entry") | Q(created_by__isnull=False),
                name="fact_manual_entry_has_author",
            ),
            models.CheckConstraint(
                condition=Q(report__isnull=True) | Q(tier__in=["C", "D"]),
                name="fact_report_tier_c_or_d",
            ),
            models.CheckConstraint(
                condition=~Q(status="superseded") | Q(superseded_by__isnull=False),
                name="fact_superseded_has_successor",
            ),
        ]
        indexes = [
            models.Index(
                fields=["industry_code", "geography", "-period_end"],
                name="fact_cache_lookup_idx",
                condition=Q(status="active"),
            ),
            models.Index(fields=["source", "dataset", "series_id"], name="fact_series_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.label} = {self.value} ({self.period_label}, {self.geography})"


class Assumption(UUIDModel):
    estimate = models.ForeignKey(
        "estimates.Estimate", on_delete=models.CASCADE, related_name="assumptions"
    )
    key = models.CharField(max_length=100)
    label = models.CharField(max_length=300)
    unit = models.CharField(max_length=20, choices=FactUnit.choices)
    currency = currency_field(null=True, blank=True)
    value_low = decimal_field()
    value_base = decimal_field()
    value_high = decimal_field()
    rationale = models.TextField()
    origin = models.CharField(max_length=10, choices=AssumptionOrigin.choices)
    version = models.IntegerField(default=1)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assumptions_updated",
    )
    supporting_facts = models.ManyToManyField(
        Fact, blank=True, related_name="supported_assumptions"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["estimate", "key"], name="assumption_estimate_key_uniq"
            ),
            choices_check("unit", FactUnit, "assumption_unit_valid"),
            choices_check("origin", AssumptionOrigin, "assumption_origin_valid"),
            ordered_range_check("value", "assumption_range_ordered"),
            models.CheckConstraint(
                condition=~Q(unit="percent") | Q(value_low__gte=0, value_high__lte=100),
                name="assumption_percent_bounds",
            ),
            models.CheckConstraint(
                condition=~Q(unit="money") | Q(currency__isnull=False),
                name="assumption_money_has_currency",
            ),
            currency_check("currency", "assumption_currency_iso"),
        ]

    def __str__(self) -> str:
        return f"{self.key} = {self.value_base} ({self.value_low}–{self.value_high})"


class AssumptionHistory(models.Model):
    id = models.BigAutoField(primary_key=True)
    assumption = models.ForeignKey(Assumption, on_delete=models.CASCADE, related_name="history")
    version = models.IntegerField()
    value_low = decimal_field()
    value_base = decimal_field()
    value_high = decimal_field()
    rationale = models.TextField()
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    changed_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["assumption", "version"], name="assumptionhistory_version_uniq"
            ),
        ]
        ordering = ("assumption", "version")

    def __str__(self) -> str:
        return f"{self.assumption_id} v{self.version}"
