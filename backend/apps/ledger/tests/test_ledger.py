"""Fact and assumption rules: database CHECKs, idempotent recording, supersession, versions."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.ledger.models import AssumptionHistory, Fact, FactStatus
from apps.ledger.services import NewFact, create_assumption, create_fact, update_assumption
from core.exceptions import VersionMismatch
from tests.factories import DataSourceFactory, EstimateFactory, FactFactory, SnapshotFactory

pytestmark = pytest.mark.django_db


def _violates(name: str, **fields: object) -> None:
    with pytest.raises(IntegrityError, match=name), transaction.atomic():
        FactFactory.create(**fields)


def test_fact_checks_are_enforced_by_the_database() -> None:
    _violates("fact_money_has_currency", unit="money", currency=None)
    _violates("fact_period_ordered", period_start=date(2024, 1, 1), period_end=date(2023, 1, 1))
    _violates("fact_api_field_has_snapshot", snapshot=None)
    _violates("fact_quoted_text_has_quote", extraction_method="quoted_text", quote="")
    _violates("fact_manual_entry_has_author", extraction_method="manual_entry", snapshot=None)
    _violates("fact_superseded_has_successor", status="superseded")


def _new_fact(**overrides: object) -> NewFact:
    source = DataSourceFactory.create(slug="census_cbp")
    base = NewFact(
        label="Establishments, NAICS 541940, US",
        value=Decimal(34296),
        unit="count",
        period_label="2023",
        period_start=date(2023, 1, 1),
        period_end=date(2023, 12, 31),
        geography="US",
        source=source,
        extraction_method="api_field",
        extraction_path="/1/0",
        source_url="https://api.census.gov/data/2023/cbp",
        tier="A",
        retrieved_at=timezone.now(),
        series_id="ESTAB",
        snapshot=SnapshotFactory.create(source=source),
    )
    return replace(base, **overrides)  # type: ignore[arg-type]


def test_create_fact_is_idempotent_and_supersedes_older_values() -> None:
    first, created = create_fact(_new_fact())
    again, created_again = create_fact(_new_fact(snapshot=first.snapshot))
    assert created and not created_again and again.pk == first.pk

    revised, _ = create_fact(_new_fact(value=Decimal(34300)))  # new snapshot = new observation
    first.refresh_from_db()
    assert first.status == FactStatus.SUPERSEDED
    assert first.superseded_by_id == revised.pk
    assert Fact.objects.filter(status=FactStatus.ACTIVE, series_id="ESTAB").count() == 1


def test_report_figures_must_be_tier_c_or_d() -> None:
    from apps.ledger.models import PublishedReport

    report = PublishedReport.objects.create(
        publisher="Analyst firm",
        title="Market report",
        url="https://example.org/r",
        method_disclosed=False,
    )
    with pytest.raises(ValueError):
        create_fact(_new_fact(report=report, tier="A"))


def test_assumption_versions_and_conflicts() -> None:
    estimate = EstimateFactory.create()
    a = create_assumption(
        estimate=estimate,
        key="adoption",
        label="Adoption",
        unit="percent",
        low=Decimal(10),
        base=Decimal(20),
        high=Decimal(30),
        rationale="Initial.",
    )
    updated = update_assumption(
        a.pk,
        expected_version=1,
        low=Decimal(15),
        base=Decimal(25),
        high=Decimal(35),
        rationale="Analyst view.",
        user=estimate.created_by,
    )
    assert updated.version == 2 and updated.origin == "user"
    assert AssumptionHistory.objects.filter(assumption=a).count() == 2
    with pytest.raises(VersionMismatch):
        update_assumption(
            a.pk,
            expected_version=1,
            low=Decimal(1),
            base=Decimal(2),
            high=Decimal(3),
            rationale="Stale edit.",
            user=estimate.created_by,
        )
    with pytest.raises(ValueError):
        create_assumption(
            estimate=estimate,
            key="bad",
            label="Bad",
            unit="percent",
            low=Decimal(10),
            base=Decimal(120),
            high=Decimal(130),
            rationale="Over 100.",
        )


def test_fact_endpoint_requires_sign_in_and_hides_nothing_secret(
    viewer: User, client_for: Callable[[User | None], APIClient]
) -> None:
    fact = FactFactory.create()
    assert client_for(None).get(f"/api/v1/facts/{fact.pk}").status_code == 401
    response = client_for(viewer).get(f"/api/v1/facts/{fact.pk}")
    assert response.status_code == 200
    body = response.json()
    assert body["value"] == "1000.000000"
    assert body["tier"] == "A"
    assert "storage_key" not in str(body)
