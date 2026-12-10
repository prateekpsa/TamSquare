"""Builders for estimate API tests: a completed estimate with a small lineage graph."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.estimates import events, services
from apps.estimates.models import (
    CalcInput,
    CalcNode,
    Estimate,
    EstimateResult,
    EstimateStatus,
    MethodRun,
)
from apps.ledger.models import Assumption, Fact
from apps.taxonomy.models import ClassificationSystem, IndustryCode
from tests.factories import AssumptionFactory, EstimateFactory, FactFactory

SPEC: dict[str, Any] = {
    "product": "Veterinary practice-management software",
    "buyer_type": "b2b",
    "buyer_description": "Veterinary clinics",
    "geographies": ["US"],
    "target_year": 2026,
    "currency": "USD",
    "value_basis": "annual_revenue",
    "sam_segments": [],
    "som": {"horizon_years": 3},
    "search_terms": ["veterinary software"],
}


@dataclass
class Built:
    estimate: Estimate
    fact: Fact
    share: Assumption
    spend: Assumption
    inner: CalcNode
    root: CalcNode
    result: EstimateResult


def industry_code(system: str = "naics_2022", code: str = "541940") -> IndustryCode:
    cls, _ = ClassificationSystem.objects.get_or_create(
        slug=system,
        defaults={"name": system, "version": "2022", "source_url": "https://www.census.gov/"},
    )
    obj, _ = IndustryCode.objects.get_or_create(
        system=cls, code=code, defaults={"title": "Veterinary Services", "level": 6}
    )
    return obj


def node(estimate: Estimate, key: str, unit: str, value: str, revision: int = 1) -> CalcNode:
    v = Decimal(value)
    return CalcNode.objects.create(
        estimate=estimate,
        revision=revision,
        key=key,
        label=key.replace("_", " "),
        formula_id="bottom_up.v1",
        expression="a × b",
        unit=unit,
        currency="USD" if unit == "money" else None,
        value_low=v * Decimal("0.8"),
        value_base=v,
        value_high=v * Decimal("1.2"),
    )


def completed_estimate(
    owner: User, *, confidentiality: str = "internal", status: str = EstimateStatus.COMPLETED
) -> Built:
    estimate = EstimateFactory.create(
        created_by=owner,
        confidentiality=confidentiality,
        status=status,
        completed_at=timezone.now() if status == EstimateStatus.COMPLETED else None,
        current_revision=1,
        spec=dict(SPEC),
    )
    fact = FactFactory.create(label="Veterinary establishments", value=Decimal("34512"))
    share = AssumptionFactory.create(estimate=estimate, key="adoption_share")
    spend = AssumptionFactory.create(
        estimate=estimate,
        key="annual_spend",
        label="Annual spend per clinic",
        unit="money",
        currency="USD",
        value_low=Decimal("900"),
        value_base=Decimal("1200"),
        value_high=Decimal("1500"),
    )
    share.supporting_facts.add(FactFactory.create(label="Survey: cloud use 31%"))
    inner = node(estimate, "us.eligible_clinics", "count", "10353.6")
    CalcInput.objects.create(node=inner, role="buyers", fact=fact)
    CalcInput.objects.create(node=inner, role="share", assumption=share, assumption_version=1)
    root = node(estimate, "us.tam", "money", "12424320")
    CalcInput.objects.create(node=root, role="buyers", input_node=inner)
    CalcInput.objects.create(node=root, role="price", assumption=spend, assumption_version=1)
    MethodRun.objects.create(
        estimate=estimate,
        revision=1,
        measure="TAM",
        method="bottom_up",
        formula_id="bottom_up.v1",
        status="succeeded",
        value_low=root.value_low,
        value_base=root.value_base,
        value_high=root.value_high,
        weight=Decimal("1"),
        grade="B",
        output_node=root,
    )
    result = EstimateResult.objects.create(
        estimate=estimate,
        revision=1,
        measure="TAM",
        value_low=root.value_low,
        value_base=root.value_base,
        value_high=root.value_high,
        currency="USD",
        grade="B",
    )
    events.publish(estimate.pk, "status_changed", {"status": "running"})
    events.publish(estimate.pk, "results_ready", {"revision": 1})
    if status == EstimateStatus.COMPLETED:
        events.publish(estimate.pk, "completed", {"status": "completed"})
    return Built(estimate, fact, share, spend, inner, root, result)


def fake_calculation(estimate: Estimate) -> None:
    """Stand-in for apps.calc.pipeline.run_calculation: a new revision with the same TAM."""
    latest = EstimateResult.objects.filter(estimate=estimate).order_by("-revision").first()
    revision = estimate.current_revision + 1
    if latest is not None:
        EstimateResult.objects.create(
            estimate=estimate,
            revision=revision,
            measure=latest.measure,
            value_low=latest.value_low,
            value_base=latest.value_base,
            value_high=latest.value_high,
            currency=latest.currency,
            grade=latest.grade,
        )
    Estimate.objects.filter(pk=estimate.pk).update(current_revision=revision)


def patch_background(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Replace the agent queue and the calculation pipeline (written by other workstreams)."""
    queued: list[tuple[str, str]] = []
    monkeypatch.setattr(services, "_enqueue", lambda name, eid: queued.append((name, eid)))
    monkeypatch.setattr(services, "_calculate", fake_calculation)
    return queued
