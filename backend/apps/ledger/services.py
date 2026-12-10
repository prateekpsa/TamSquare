"""create_fact(), supersede_fact(), create_assumption(), update_assumption().

Facts are never edited: a new release of the same data point creates a new fact and marks the
old one `superseded`. Assumption edits use optimistic concurrency (`version`) and keep history.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.ledger.models import (
    Assumption,
    AssumptionHistory,
    AssumptionOrigin,
    Fact,
    FactStatus,
    PublishedReport,
)
from apps.sources.models import Dataset, DataSource, RawSnapshot
from apps.taxonomy.models import IndustryCode
from core.decimal_utils import quantize
from core.exceptions import VersionMismatch


@dataclass
class NewFact:
    """Everything needed to record a fact. Connectors produce these via FactDraft."""

    label: str
    value: Decimal
    unit: str
    period_label: str
    period_start: date
    period_end: date
    geography: str
    source: DataSource
    extraction_method: str
    source_url: str
    tier: str
    retrieved_at: datetime
    currency: str | None = None
    price_basis: str | None = None
    industry_code: IndustryCode | None = None
    dataset: Dataset | None = None
    series_id: str = ""
    snapshot: RawSnapshot | None = None
    report: PublishedReport | None = None
    extraction_path: str | None = None
    quote: str | None = None
    page_ref: str | None = None
    release_date: date | None = None
    created_by: Any = None
    extra_key: dict[str, Any] = field(default_factory=dict)


def _series_identity(f: NewFact) -> dict[str, Any]:
    return {
        "source": f.source.slug,
        "dataset": f.dataset.external_id if f.dataset else None,
        "series": f.series_id,
        "geography": f.geography,
        "industry_code": f.industry_code.pk if f.industry_code else None,
        "period": f.period_label,
        "label": f.label,
        "unit": f.unit,
        "currency": f.currency,
        **f.extra_key,
    }


def natural_key(f: NewFact) -> str:
    """Hash of what identifies one observation from one response or quote (schema §3.4)."""
    evidence = f.snapshot.content_sha256 if f.snapshot else (f.quote or "")
    payload = {**_series_identity(f), "evidence": evidence, "path": f.extraction_path or ""}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


@transaction.atomic
def create_fact(new: NewFact) -> tuple[Fact, bool]:
    """Record a fact once; supersede older active facts for the same series and period."""
    key = natural_key(new)
    existing = Fact.objects.filter(natural_key_sha256=key).first()
    if existing is not None:
        return existing, False
    if new.report is not None and new.tier not in ("C", "D"):
        raise ValueError("published-report figures are tier C or D only")
    fact = Fact(
        natural_key_sha256=key,
        label=new.label[:300],
        value=quantize(new.value),
        unit=new.unit,
        currency=new.currency,
        price_basis=new.price_basis,
        period_label=new.period_label,
        period_start=new.period_start,
        period_end=new.period_end,
        geography=new.geography,
        industry_code=new.industry_code,
        source=new.source,
        dataset=new.dataset,
        series_id=new.series_id,
        snapshot=new.snapshot,
        report=new.report,
        extraction_method=new.extraction_method,
        extraction_path=new.extraction_path,
        quote=new.quote,
        page_ref=new.page_ref,
        source_url=new.source_url,
        tier=new.tier,
        release_date=new.release_date,
        retrieved_at=new.retrieved_at,
        created_by=new.created_by,
    )
    try:
        with transaction.atomic():
            fact.save()
    except IntegrityError:
        # A concurrent worker recorded the same observation first.
        return Fact.objects.get(natural_key_sha256=key), False
    older = Fact.objects.filter(
        source=new.source,
        dataset=new.dataset,
        series_id=new.series_id,
        geography=new.geography,
        industry_code=new.industry_code,
        period_label=new.period_label,
        label=fact.label,
        status=FactStatus.ACTIVE,
    ).exclude(pk=fact.pk)
    for old in older:
        supersede_fact(old, fact)
    return fact, True


def supersede_fact(old: Fact, new: Fact) -> None:
    if old.pk == new.pk:
        raise ValueError("a fact cannot supersede itself")
    old.status = FactStatus.SUPERSEDED
    old.superseded_by = new
    old.save(update_fields=["status", "superseded_by", "updated_at"])


def _check_range(unit: str, low: Decimal, base: Decimal, high: Decimal) -> None:
    if not low <= base <= high:
        raise ValueError("range must satisfy low ≤ base ≤ high")
    if unit == "percent" and (low < 0 or high > 100):
        raise ValueError("percent values must be within 0–100")


@transaction.atomic
def create_assumption(
    *,
    estimate: Any,
    key: str,
    label: str,
    unit: str,
    low: Decimal,
    base: Decimal,
    high: Decimal,
    rationale: str,
    origin: str = AssumptionOrigin.AGENT,
    currency: str | None = None,
    user: Any = None,
    supporting_facts: list[Fact] | None = None,
) -> Assumption:
    _check_range(unit, low, base, high)
    assumption = Assumption.objects.create(
        estimate=estimate,
        key=key,
        label=label,
        unit=unit,
        currency=currency,
        value_low=quantize(low),
        value_base=quantize(base),
        value_high=quantize(high),
        rationale=rationale,
        origin=origin,
        version=1,
        updated_by=user,
    )
    if supporting_facts:
        assumption.supporting_facts.set(supporting_facts)
    _history(assumption, user)
    return assumption


@transaction.atomic
def update_assumption(
    assumption_id: Any,
    *,
    expected_version: int,
    low: Decimal,
    base: Decimal,
    high: Decimal,
    rationale: str,
    user: Any,
) -> Assumption:
    """Optimistic concurrency: raises VersionMismatch (412) if someone changed it first."""
    assumption = Assumption.objects.select_for_update().get(pk=assumption_id)
    if assumption.version != expected_version:
        raise VersionMismatch()
    _check_range(assumption.unit, low, base, high)
    assumption.value_low = quantize(low)
    assumption.value_base = quantize(base)
    assumption.value_high = quantize(high)
    assumption.rationale = rationale
    assumption.origin = AssumptionOrigin.USER
    assumption.version += 1
    assumption.updated_by = user
    assumption.save()
    _history(assumption, user)
    return assumption


def _history(assumption: Assumption, user: Any) -> None:
    AssumptionHistory.objects.create(
        assumption=assumption,
        version=assumption.version,
        value_low=assumption.value_low,
        value_base=assumption.value_base,
        value_high=assumption.value_high,
        rationale=assumption.rationale,
        changed_by=user,
        changed_at=timezone.now(),
    )
