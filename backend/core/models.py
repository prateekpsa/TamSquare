"""Abstract model bases and shared field types (database_schema.md §1)."""

import uuid
from typing import Any

from django.db import models


class TimeStampedModel(models.Model):
    """`created_at` / `updated_at` in UTC on every table."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UUIDModel(TimeStampedModel):
    """UUID v4 primary key for every table exposed through the API."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class CIEmailField(models.EmailField):
    """Case-insensitive email stored as PostgreSQL CITEXT (needs the citext extension)."""

    def db_type(self, connection: Any) -> str:
        return "citext"


def decimal_field(**kwargs: Any) -> Any:
    """NUMERIC(30, 6) for statistical values; never floating point.

    Typed Any: django-stubs cannot see null=True through a helper.
    """
    return models.DecimalField(max_digits=30, decimal_places=6, **kwargs)


def currency_field(**kwargs: Any) -> Any:
    """ISO 4217 currency code (typed Any for the same reason as decimal_field)."""
    return models.CharField(max_length=3, **kwargs)


class Tier(models.TextChoices):
    A = "A", "Official statistics"
    B = "B", "Regulatory filings"
    C = "C", "Company or vendor pages; large-firm reports with disclosed method"
    D = "D", "Press, analyst summaries, figures without traceable method"


class Grade(models.TextChoices):
    A = "A"
    B = "B"
    C = "C"
    D = "D"


class Measure(models.TextChoices):
    TAM = "TAM"
    SAM = "SAM"
    SOM = "SOM"


class Method(models.TextChoices):
    BOTTOM_UP = "bottom_up"
    TOP_DOWN = "top_down"
    SUPPLY_SIDE = "supply_side"
    TRADE_FLOW = "trade_flow"
    PUBLISHED = "published"


class Route(models.TextChoices):
    TOP_DOWN = "top_down"
    BOTTOM_UP = "bottom_up"


class FactUnit(models.TextChoices):
    COUNT = "count"
    MONEY = "money"
    PERCENT = "percent"
    RATIO = "ratio"
    PERSONS = "persons"
    QUANTITY = "quantity"


class Confidentiality(models.TextChoices):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"


def choices_check(
    field: str, choices: type[models.TextChoices], name: str
) -> models.CheckConstraint:
    """CHECK constraint listing the allowed TEXT values (database_schema.md §1: enums)."""
    return models.CheckConstraint(condition=models.Q(**{f"{field}__in": choices.values}), name=name)


def nullable_choices_check(
    field: str, choices: type[models.TextChoices], name: str
) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=models.Q(**{f"{field}__isnull": True})
        | models.Q(**{f"{field}__in": choices.values}),
        name=name,
    )


def ordered_range_check(prefix: str, name: str, nullable: bool = False) -> models.CheckConstraint:
    """low ≤ base ≤ high. With `nullable`, the three values are either all NULL or all set and
    ordered: a partly NULL row would make the comparison NULL, which a CHECK accepts."""
    low, base, high = f"{prefix}_low", f"{prefix}_base", f"{prefix}_high"
    ordered = models.Q(**{f"{low}__lte": models.F(base)}) & models.Q(
        **{f"{base}__lte": models.F(high)}
    )
    if nullable:
        all_set = (
            models.Q(**{f"{low}__isnull": False})
            & models.Q(**{f"{base}__isnull": False})
            & models.Q(**{f"{high}__isnull": False})
        )
        all_null = (
            models.Q(**{f"{low}__isnull": True})
            & models.Q(**{f"{base}__isnull": True})
            & models.Q(**{f"{high}__isnull": True})
        )
        ordered = (all_set & ordered) | all_null
    return models.CheckConstraint(condition=ordered, name=name)


CURRENCY_PATTERN = r"^[A-Z]{3}$"
SHA256_HEX_PATTERN = r"^[0-9a-f]{64}$"


def currency_check(field: str, name: str) -> models.CheckConstraint:
    """ISO 4217 code: three upper-case letters (the schema's CHAR(3)); NULL passes."""
    return models.CheckConstraint(
        condition=models.Q(**{f"{field}__isnull": True})
        | models.Q(**{f"{field}__regex": CURRENCY_PATTERN}),
        name=name,
    )


def sha256_hex_check(field: str, name: str) -> models.CheckConstraint:
    """Lower-case hex SHA-256 digest, as hashlib's hexdigest() gives (the schema's CHAR(64))."""
    return models.CheckConstraint(
        condition=models.Q(**{f"{field}__regex": SHA256_HEX_PATTERN}), name=name
    )
