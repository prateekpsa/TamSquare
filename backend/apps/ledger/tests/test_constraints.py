"""Each ledger CHECK and UNIQUE constraint rejects bad data at the database, bypassing the
service-layer checks (database_schema.md §3.4)."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.ledger.models import Assumption, AssumptionHistory, Fact, PublishedReport
from tests.factories import AssumptionFactory, FactFactory

pytestmark = pytest.mark.django_db


def _report(url: str = "https://www.example.com/report") -> PublishedReport:
    return PublishedReport.objects.create(
        publisher="Example & Co", title="Market outlook", url=url, method_disclosed=True
    )


def _fact(**fields: Any) -> Fact:
    return FactFactory.create(**fields)


def _assumption(**fields: Any) -> Assumption:
    return AssumptionFactory.create(**fields)


def _history(assumption: Assumption, version: int) -> AssumptionHistory:
    return AssumptionHistory.objects.create(
        assumption=assumption,
        version=version,
        value_low=assumption.value_low,
        value_base=assumption.value_base,
        value_high=assumption.value_high,
        rationale=assumption.rationale,
        changed_at=timezone.now(),
    )


def _duplicate_supporting_fact() -> None:
    assumption, fact = _assumption(), FactFactory.create()
    through = Assumption.supporting_facts.through
    through.objects.create(assumption=assumption, fact=fact)
    through.objects.create(assumption=assumption, fact=fact)


def _duplicate_assumption_key() -> None:
    first = _assumption(key="adoption_rate")
    _assumption(estimate=first.estimate, key="adoption_rate")


def _duplicate_history_version() -> None:
    assumption = _assumption()
    _history(assumption, 1)
    _history(assumption, 1)


CASES: list[tuple[str, Callable[[], object]]] = [
    # published reports
    ("publishedreport_url", lambda: (_report(), _report())),
    # facts
    ("natural_key_sha256", lambda: _fact(natural_key_sha256=_fact().natural_key_sha256)),
    ("fact_natural_key_hex", lambda: _fact(natural_key_sha256="not-a-hash")),
    ("fact_natural_key_hex", lambda: _fact(natural_key_sha256="AB" * 32)),
    ("fact_unit_valid", lambda: _fact(unit="dollars")),
    ("fact_tier_valid", lambda: _fact(tier="E")),
    ("fact_extraction_valid", lambda: _fact(extraction_method="guessed")),
    ("fact_status_valid", lambda: _fact(status="deleted")),
    ("fact_price_basis_valid", lambda: _fact(price_basis="ppp")),
    ("fact_currency_iso", lambda: _fact(unit="money", currency="usd")),
    ("fact_currency_iso", lambda: _fact(unit="money", currency="U$D")),
    ("fact_api_field_has_snapshot", lambda: _fact(extraction_path=None)),
    ("fact_quoted_text_has_quote", lambda: _fact(extraction_method="quoted_text", quote=None)),
    ("fact_report_tier_c_or_d", lambda: _fact(report=_report(), tier="A")),
    ("fact_report_tier_c_or_d", lambda: _fact(report=_report(), tier="B")),
    # assumptions
    ("assumption_estimate_key_uniq", _duplicate_assumption_key),
    ("assumption_unit_valid", lambda: _assumption(unit="dollars")),
    ("assumption_origin_valid", lambda: _assumption(origin="oracle")),
    ("assumption_range_ordered", lambda: _assumption(value_low=Decimal("35"))),
    ("assumption_range_ordered", lambda: _assumption(value_high=Decimal("25"))),
    ("assumption_percent_bounds", lambda: _assumption(value_low=Decimal("-1"))),
    ("assumption_percent_bounds", lambda: _assumption(value_high=Decimal("100.5"))),
    ("assumption_money_has_currency", lambda: _assumption(unit="money", currency=None)),
    ("assumption_currency_iso", lambda: _assumption(unit="money", currency="eur")),
    ("assumption_id, fact_id", _duplicate_supporting_fact),
    ("assumptionhistory_version_uniq", _duplicate_history_version),
]


@pytest.mark.parametrize(("constraint", "build"), CASES)
def test_ledger_constraints_reject_bad_rows(constraint: str, build: Callable[[], object]) -> None:
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        build()


def test_valid_rows_save() -> None:
    _fact(report=_report(), tier="C", extraction_method="quoted_text", quote="34,512 clinics")
    _fact(unit="money", currency="USD", price_basis="nominal")
    _assumption(
        unit="money",
        currency="EUR",
        value_low=Decimal("150"),
        value_base=Decimal("400"),
        value_high=Decimal("900"),
    )
    _assumption(unit="percent", value_low=Decimal("0"), value_high=Decimal("100"))
    assert AssumptionHistory.objects.count() == 0
