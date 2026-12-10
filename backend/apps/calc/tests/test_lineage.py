"""Persist a two-method TAM and check every number traces back (the Phase 1 gate in small)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.calc.engine import CalcError, run_formula
from apps.calc.grading import grade
from apps.calc.lineage import verify_lineage
from apps.calc.persist import LineageWriter, assumption_value, fact_value, new_revision
from apps.calc.triangulate import MethodOutcome, triangulate
from apps.estimates.models import CalcNode, Estimate
from apps.ledger.services import create_assumption
from tests.factories import EstimateFactory, FactFactory

pytestmark = pytest.mark.django_db


def _build(estimate: Estimate) -> int:
    clinics = FactFactory.create(label="Veterinary establishments", value=Decimal(34296))
    receipts = FactFactory.create(
        label="Veterinary services receipts",
        value=Decimal("62820000000"),
        unit="money",
        currency="USD",
    )
    adoption = create_assumption(
        estimate=estimate,
        key="adoption",
        label="Clinics using PM software",
        unit="percent",
        low=Decimal(70),
        base=Decimal(85),
        high=Decimal(95),
        rationale="Test range.",
    )
    spend = create_assumption(
        estimate=estimate,
        key="spend",
        label="Annual software spend per clinic",
        unit="money",
        currency="USD",
        low=Decimal(2400),
        base=Decimal(4800),
        high=Decimal(9600),
        rationale="Test range.",
    )
    share = create_assumption(
        estimate=estimate,
        key="share",
        label="Software share of receipts",
        unit="percent",
        low=Decimal("0.2"),
        base=Decimal("0.3"),
        high=Decimal("0.5"),
        rationale="Test range.",
    )
    revision = new_revision(estimate)
    writer = LineageWriter(estimate, revision)
    bu = run_formula(
        "bottom_up.v1",
        {
            "buyers": [fact_value(clinics)],
            "adoption_share": [assumption_value(adoption)],
            "annual_spend": [assumption_value(spend)],
        },
        key="tam.bottom_up",
        label="Bottom-up TAM",
        currency="USD",
    )
    td = run_formula(
        "top_down.v1",
        {"parent_market": [fact_value(receipts)], "niche_share": [assumption_value(share)]},
        key="tam.top_down",
        label="Top-down TAM",
        currency="USD",
    )
    tri = triangulate([MethodOutcome("bottom_up", bu), MethodOutcome("top_down", td)], 2026)
    g = grade(tri)
    weights = {m.method: m.weight for m in tri.methods}
    for method, node in (("bottom_up", bu), ("top_down", td)):
        writer.save_method_run(
            measure="TAM",
            method=method,
            route=None,
            formula_id=node.formula_id,
            node=node,
            weight=weights[method],
            grade=g.grade,
        )
    writer.save_result(measure="TAM", triangulation=tri, grade=g, currency="USD")
    return revision


def test_every_number_traces_to_facts_and_assumptions() -> None:
    estimate = EstimateFactory.create()
    revision = _build(estimate)
    report = verify_lineage(estimate, revision)
    assert report.ok, report.problems
    assert report.nodes_checked == 2
    assert len(report.facts) == 2
    assert len(report.assumptions) == 3


def test_tampered_node_is_detected() -> None:
    estimate = EstimateFactory.create()
    revision = _build(estimate)
    # An ordered but wrong range (the database already refuses unordered ones).
    CalcNode.objects.filter(key="tam.top_down").update(
        value_low=Decimal(1), value_base=Decimal(2), value_high=Decimal(3)
    )
    problems = verify_lineage(estimate, revision).problems
    assert any("tam.top_down" in p for p in problems)


def test_unknown_or_foreign_inputs_are_refused() -> None:
    estimate, other = EstimateFactory.create(), EstimateFactory.create()
    foreign = create_assumption(
        estimate=other,
        key="x",
        label="Other estimate's assumption",
        unit="money",
        currency="USD",
        low=Decimal(1),
        base=Decimal(2),
        high=Decimal(3),
        rationale="r",
    )
    clinics = FactFactory.create()
    node = run_formula(
        "bottom_up.v1",
        {"buyers": [fact_value(clinics)], "annual_spend": [assumption_value(foreign)]},
        key="n",
        label="n",
        currency="USD",
    )
    with pytest.raises(CalcError, match="does not belong"):
        LineageWriter(estimate, 1).save_node(node)
