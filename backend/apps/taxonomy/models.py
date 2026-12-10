"""Classification systems, industry/product codes and concordances (database_schema.md §3.2)."""

from __future__ import annotations

from django.db import models
from pgvector.django import HnswIndex, VectorField

from core.models import TimeStampedModel

EMBEDDING_DIMENSIONS = 768  # Ollama nomic-embed-text


class ClassificationSystem(TimeStampedModel):
    id = models.BigAutoField(primary_key=True)
    slug = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=200)
    version = models.CharField(max_length=20)
    source_url = models.URLField(max_length=2048)

    def __str__(self) -> str:
        return self.slug


class IndustryCode(TimeStampedModel):
    id = models.BigAutoField(primary_key=True)
    system = models.ForeignKey(ClassificationSystem, on_delete=models.PROTECT, related_name="codes")
    code = models.CharField(max_length=20)
    title = models.CharField(max_length=500)
    description = models.TextField(default="", blank=True)
    level = models.SmallIntegerField()
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="children"
    )
    embedding = VectorField(dimensions=EMBEDDING_DIMENSIONS, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["system", "code"], name="industrycode_system_code_uniq"
            ),
            models.CheckConstraint(
                condition=models.Q(level__gte=1, level__lte=8), name="industrycode_level_range"
            ),
        ]
        indexes = [
            HnswIndex(
                name="industrycode_embedding_hnsw",
                fields=["embedding"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            ),
        ]

    def __str__(self) -> str:
        return f"{self.system.slug}:{self.code} {self.title}"


class ConcordanceRelation(models.TextChoices):
    EXACT = "exact"
    PARTIAL = "partial"


class CodeConcordance(TimeStampedModel):
    id = models.BigAutoField(primary_key=True)
    from_code = models.ForeignKey(
        IndustryCode, on_delete=models.CASCADE, related_name="concordances_from"
    )
    to_code = models.ForeignKey(
        IndustryCode, on_delete=models.CASCADE, related_name="concordances_to"
    )
    relation = models.CharField(max_length=20, choices=ConcordanceRelation.choices)
    weight = models.DecimalField(max_digits=7, decimal_places=6, null=True, blank=True)
    source_url = models.URLField(max_length=2048)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["from_code", "to_code"], name="concordance_pair_uniq"),
            models.CheckConstraint(
                condition=~models.Q(from_code=models.F("to_code")), name="concordance_not_self"
            ),
            models.CheckConstraint(
                condition=models.Q(relation__in=ConcordanceRelation.values),
                name="concordance_relation_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(weight__isnull=True) | models.Q(weight__gt=0, weight__lte=1),
                name="concordance_weight_range",
            ),
        ]
