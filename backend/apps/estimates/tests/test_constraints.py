"""Each estimates CHECK and UNIQUE constraint rejects bad data (database_schema.md §3.5)."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.db import IntegrityError, connection, transaction
from django.db.models.deletion import ProtectedError

from apps.estimates.models import (
    CalcInput,
    CalcNode,
    CodeMapping,
    Estimate,
    EstimateResult,
    EstimateStep,
    MethodRun,
    Narrative,
    SamSegment,
    SomSetting,
)
from apps.estimates.tests.helpers import industry_code, node
from apps.ledger.models import Fact
from tests.factories import AssumptionFactory, EstimateFactory, FactFactory, UserFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("fields", "constraint"),
    [
        ({"question": "too short"}, "estimate_question_length"),
        ({"question": "x" * 2001}, "estimate_question_length"),
        ({"status": "invented"}, "estimate_status_valid"),
        ({"confidentiality": "secret"}, "estimate_confidentiality_valid"),
        ({"target_year": 1999}, "estimate_target_year_range"),
        ({"target_year": 2101}, "estimate_target_year_range"),
        ({"status": "failed"}, "estimate_failed_has_error_code"),
        ({"status": "completed"}, "estimate_completed_has_time"),
        ({"currency": "usd"}, "estimate_currency_iso"),
        ({"langgraph_thread_id": "dup-thread"}, "langgraph_thread_id"),
    ],
)
def test_estimate_checks(fields: dict[str, object], constraint: str) -> None:
    owner = UserFactory.create(role="analyst")
    EstimateFactory.create(created_by=owner, langgraph_thread_id="dup-thread")
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        Estimate.objects.create(
            created_by=owner, **{"question": "A valid market question here", **fields}
        )


def test_valid_estimate_saves() -> None:
    assert EstimateFactory.create().current_revision == 0
    # Many estimates may have no LangGraph thread yet.
    EstimateFactory.create_batch(2, langgraph_thread_id=None)


# --- Child tables -----------------------------------------------------------------------------


def _step(estimate: Estimate | None = None, **fields: Any) -> EstimateStep:
    return EstimateStep.objects.create(
        estimate=estimate or EstimateFactory.create(),
        **{"step": "parse_question", "status": "succeeded", **fields},
    )


def _mapping(estimate: Estimate | None = None, **fields: Any) -> CodeMapping:
    return CodeMapping.objects.create(
        estimate=estimate or EstimateFactory.create(),
        industry_code=industry_code(),
        **{"geography": "US", "confidence": Decimal("0.9"), "proposed_by": "agent", **fields},
    )


def _segment(estimate: Estimate | None = None, **fields: Any) -> SamSegment:
    return SamSegment.objects.create(
        estimate=estimate or EstimateFactory.create(),
        **{"dimension": "geography", "values": ["US"], **fields},
    )


def _run(estimate: Estimate | None = None, **fields: Any) -> MethodRun:
    values: dict[str, Any] = {
        "revision": 1,
        "measure": "TAM",
        "method": "bottom_up",
        "route": None,
        "formula_id": "bottom_up.v1",
        "status": "succeeded",
        "value_low": Decimal("1"),
        "value_base": Decimal("2"),
        "value_high": Decimal("3"),
        **fields,
    }
    return MethodRun.objects.create(estimate=estimate or EstimateFactory.create(), **values)


def _node(estimate: Estimate | None = None, key: str = "us.tam", **fields: Any) -> CalcNode:
    n = node(estimate or EstimateFactory.create(), key, "money", "100")
    if fields:
        for name, value in fields.items():
            setattr(n, name, value)
        n.save()
    return n


def _input(**fields: Any) -> CalcInput:
    n = _node()
    values = {"node": n, "role": "buyers", **fields}
    if values.get("input_node") == "self":
        values["input_node"] = n
    return CalcInput.objects.create(**values)


def _result(estimate: Estimate | None = None, **fields: Any) -> EstimateResult:
    values: dict[str, Any] = {
        "revision": 1,
        "measure": "TAM",
        "value_low": Decimal("1"),
        "value_base": Decimal("2"),
        "value_high": Decimal("3"),
        "currency": "USD",
        "grade": "B",
        **fields,
    }
    return EstimateResult.objects.create(estimate=estimate or EstimateFactory.create(), **values)


def _narrative(estimate: Estimate | None = None, **fields: Any) -> Narrative:
    values: dict[str, Any] = {
        "revision": 1,
        "template_text": "TAM is {tam}.",
        "validated": True,
        "model_name": "m",
        **fields,
    }
    return Narrative.objects.create(estimate=estimate or EstimateFactory.create(), **values)


def _twice(build: Callable[..., Any]) -> Callable[[], None]:
    """Insert the same row twice for the same estimate."""

    def run() -> None:
        estimate = EstimateFactory.create()
        build(estimate)
        build(estimate)

    return run


CASES: list[tuple[str, Callable[[], object]]] = [
    # estimate steps
    ("estimatestep_attempt_uniq", _twice(_step)),
    ("estimatestep_step_valid", lambda: _step(step="dream")),
    ("estimatestep_status_valid", lambda: _step(status="paused")),
    # code mappings
    ("codemapping_uniq", _twice(_mapping)),
    ("codemapping_confidence_range", lambda: _mapping(confidence=Decimal("1.001"))),
    ("codemapping_confidence_range", lambda: _mapping(confidence=Decimal("-0.001"))),
    ("codemapping_proposed_by_valid", lambda: _mapping(proposed_by="system")),
    ("codemapping_confirmed_has_user", lambda: _mapping(confirmed=True)),
    # SAM segments and SOM settings
    ("samsegment_uniq", _twice(_segment)),
    ("samsegment_dimension_valid", lambda: _segment(dimension="colour")),
    (
        "somsetting_horizon_range",
        lambda: SomSetting.objects.create(estimate=EstimateFactory.create(), horizon_years=0),
    ),
    (
        "somsetting_horizon_range",
        lambda: SomSetting.objects.create(estimate=EstimateFactory.create(), horizon_years=11),
    ),
    # method runs; two TAM rows with NULL route collide because the index uses COALESCE
    ("methodrun_uniq", _twice(_run)),
    ("methodrun_uniq", _twice(lambda e: _run(e, measure="SAM", route="top_down"))),
    ("methodrun_measure_valid", lambda: _run(measure="XAM")),
    ("methodrun_method_valid", lambda: _run(method="guess")),
    ("methodrun_route_valid", lambda: _run(route="sideways")),
    ("methodrun_status_valid", lambda: _run(status="pending")),
    ("methodrun_grade_valid", lambda: _run(grade="E")),
    ("methodrun_route_for_sam_som", lambda: _run(measure="SAM")),
    ("methodrun_route_for_sam_som", lambda: _run(measure="SOM")),
    ("methodrun_range_ordered", lambda: _run(value_low=Decimal("2.5"))),
    ("methodrun_range_ordered", lambda: _run(value_low=None)),
    ("methodrun_range_ordered", lambda: _run(value_high=None)),
    (
        "methodrun_succeeded_has_value",
        lambda: _run(value_low=None, value_base=None, value_high=None),
    ),
    ("methodrun_values_only_when_succeeded", lambda: _run(status="insufficient_data")),
    (
        "methodrun_values_only_when_succeeded",
        lambda: _run(status="failed"),
    ),
    ("methodrun_weight_range", lambda: _run(weight=Decimal("1.5"))),
    ("methodrun_weight_range", lambda: _run(weight=Decimal("-0.1"))),
    # calc nodes and inputs
    ("calcnode_key_uniq", _twice(_node)),
    ("calcnode_unit_valid", lambda: _node(unit="dollars")),
    ("calcnode_range_ordered", lambda: _node(value_low=Decimal("1000"))),
    ("calcnode_currency_iso", lambda: _node(currency="US")),
    ("calcinput_exactly_one_source", lambda: _input()),
    (
        "calcinput_exactly_one_source",
        lambda: _input(fact=FactFactory.create(), input_node=_node(key="other")),
    ),
    ("calcinput_assumption_has_version", lambda: _input(assumption=AssumptionFactory.create())),
    ("calcinput_not_self", lambda: _input(input_node="self")),
    # results
    ("estimateresult_uniq", _twice(_result)),
    ("estimateresult_measure_valid", lambda: _result(measure="XAM")),
    ("estimateresult_grade_valid", lambda: _result(grade="F")),
    ("estimateresult_range_ordered", lambda: _result(value_high=Decimal("1.5"))),
    ("estimateresult_som_has_horizon", lambda: _result(measure="SOM")),
    ("estimateresult_currency_iso", lambda: _result(currency="eur")),
    # narratives
    ("narrative_uniq", _twice(_narrative)),
    ("narrative_only_validated", lambda: _narrative(validated=False)),
]


@pytest.mark.parametrize(("constraint", "build"), CASES)
def test_estimate_child_constraints_reject_bad_rows(
    constraint: str, build: Callable[[], object]
) -> None:
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        build()


def test_valid_child_rows_save() -> None:
    estimate = EstimateFactory.create()
    user = UserFactory.create(role="analyst")
    _step(estimate)
    _step(estimate, attempt=2, status="failed")
    _mapping(estimate, confirmed=True, confirmed_by=user)
    _segment(estimate)
    SomSetting.objects.create(estimate=estimate, horizon_years=10)
    _run(estimate)
    _run(estimate, method="top_down", route="top_down")  # TAM with a route is a different row
    _run(
        estimate,
        measure="SAM",
        route="bottom_up",
        status="insufficient_data",
        value_low=None,
        value_base=None,
        value_high=None,
    )
    _result(estimate, measure="SOM", horizon_years=3)
    _narrative(estimate)
    assert MethodRun.objects.filter(estimate=estimate).count() == 3


def test_fact_used_by_a_calc_input_cannot_be_deleted() -> None:
    fact = FactFactory.create()
    _input(fact=fact)
    with pytest.raises(ProtectedError), transaction.atomic():
        fact.delete()
    # The foreign key is also enforced by the database, not only by Django's collector.
    with (
        pytest.raises(IntegrityError, match="calcinput"),
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute("DELETE FROM ledger_fact WHERE id = %s", [fact.pk])
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    assert Fact.objects.filter(pk=fact.pk).exists()
