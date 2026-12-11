"""Calculation pipeline (Contract 4) and property tests over every registered formula."""

from __future__ import annotations

import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from apps.calc.formulas.aggregate import blend_role
from apps.calc.formulas.registry import MONEY, PERCENT, Formula, all_formulas
from apps.calc.lineage import verify_lineage
from apps.calc.pipeline import run_calculation
from apps.calc.ranges import Range
from apps.calc.triangulate import InsufficientEvidence
from apps.estimates.models import (
    CalcInput,
    CalcNode,
    Estimate,
    MethodRun,
    SamSegment,
    SomSetting,
)
from apps.ledger.models import Assumption, Fact
from apps.ledger.services import create_assumption, update_assumption
from tests.factories import EstimateFactory, FactFactory

D = Decimal


# --- helpers ----------------------------------------------------------------------------------


def _fact(value: object, unit: str = "count", **kw: Any) -> Fact:
    fact: Fact = FactFactory.create(value=D(str(value)), unit=unit, **kw)
    return fact


def _assume(
    estimate: Estimate, key: str, unit: str, low: object, base: object, high: object, **kw: Any
) -> Assumption:
    return create_assumption(
        estimate=estimate,
        key=key,
        label=key.replace("_", " "),
        unit=unit,
        low=D(str(low)),
        base=D(str(base)),
        high=D(str(high)),
        rationale="Test range for the pipeline.",
        **kw,
    )


def _f(fact: Fact) -> list[dict[str, str]]:
    return [{"fact": str(fact.pk)}]


def _a(key: str) -> list[dict[str, str]]:
    return [{"assumption": key}]


def _set_plan(estimate: Estimate, plan: dict[str, Any]) -> None:
    estimate.spec = {"method_plan": plan}
    estimate.save(update_fields=["spec"])


def _single_market(estimate: Estimate, *, tier: str = "A") -> None:
    """One geography, two TAM methods: bottom-up 96M base, top-down 180M base (USD)."""
    clinics = _fact(30000, tier=tier)
    receipts = _fact("60000000000", "money", currency="USD", tier=tier)
    _assume(estimate, "adoption", "percent", 60, 80, 90)
    _assume(estimate, "spend", "money", 3000, 4000, 6000, currency="USD")
    _assume(estimate, "software_share", "percent", "0.2", "0.3", "0.5")
    _set_plan(
        estimate,
        {
            "methods": [
                {
                    "method": "bottom_up",
                    "formula_id": "bottom_up.v1",
                    "geography": "US",
                    "inputs": {
                        "buyers": _f(clinics),
                        "adoption_share": _a("adoption"),
                        "annual_spend": _a("spend"),
                    },
                },
                {
                    "method": "top_down",
                    "formula_id": "top_down.v1",
                    "geography": "US",
                    "inputs": {"parent_market": _f(receipts), "niche_share": _a("software_share")},
                },
            ]
        },
    )


# --- TAM ------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_two_geography_tam_with_fx_and_two_methods() -> None:
    estimate = EstimateFactory.create(currency="USD")
    us_clinics = _fact(30000, geography="US")
    in_clinics = _fact(50000, geography="IN")
    us_receipts = _fact("60000000000", "money", currency="USD", geography="US")
    in_receipts = _fact("200000000000", "money", currency="INR", geography="IN")
    inr_usd = _fact("0.012", "ratio", label="USD per INR", geography="IN")
    _assume(estimate, "adoption", "percent", 60, 80, 90)
    _assume(estimate, "spend_us", "money", 3000, 4000, 6000, currency="USD")
    _assume(estimate, "spend_in", "money", 50000, 80000, 120000, currency="INR")
    _assume(estimate, "software_share", "percent", "0.2", "0.3", "0.5")

    def bottom_up(geo: str, clinics: Fact, spend: str) -> dict[str, Any]:
        return {
            "method": "bottom_up",
            "formula_id": "bottom_up.v1",
            "geography": geo,
            "inputs": {
                "buyers": _f(clinics),
                "adoption_share": _a("adoption"),
                "annual_spend": _a(spend),
            },
        }

    def top_down(geo: str, receipts: Fact) -> dict[str, Any]:
        return {
            "method": "top_down",
            "formula_id": "top_down.v1",
            "geography": geo,
            "inputs": {"parent_market": _f(receipts), "niche_share": _a("software_share")},
        }

    _set_plan(
        estimate,
        {
            "methods": [
                bottom_up("US", us_clinics, "spend_us"),
                bottom_up("IN", in_clinics, "spend_in"),
                top_down("US", us_receipts),
                top_down("IN", in_receipts),
            ],
            "fx": [{"from": "INR", "to": "USD", "rate": {"fact": str(inr_usd.pk)}}],
        },
    )

    outcome = run_calculation(estimate)

    assert outcome.problems == []
    assert outcome.revision == 1
    assert set(outcome.results) == {"TAM"}
    nodes = {n.key: n for n in CalcNode.objects.filter(estimate=estimate, revision=1)}
    # 30,000 × 80% × 4,000 + 50,000 × 80% × (80,000 INR × 0.012) = 96.0M + 38.4M
    assert nodes["tam.bottom_up"].value_base == D("134400000")
    assert nodes["tam.bottom_up"].formula_id == "sum.v1"
    # 60B × 0.3% + 200B INR × 0.012 × 0.3% = 180M + 7.2M
    assert nodes["tam.top_down"].value_base == D("187200000")
    fx_nodes = [n for n in nodes.values() if n.formula_id == "fx.convert.v1"]
    assert len(fx_nodes) == 2 and all(n.currency == "USD" for n in fx_nodes)
    runs = MethodRun.objects.filter(estimate=estimate, revision=1, measure="TAM")
    assert {(r.method, r.output_node.key) for r in runs if r.output_node} == {
        ("bottom_up", "tam.bottom_up"),
        ("top_down", "tam.top_down"),
    }
    tam = outcome.results["TAM"]
    assert tam.value_base == D("160800000")  # equal weights: same tier and data age
    assert tam.currency == "USD" and not tam.divergence_flag
    assert outcome.lineage is not None and outcome.lineage.ok
    assert outcome.lineage.nodes_checked == 8  # 4 geography nodes, 2 sums, 2 fx conversions
    assert len(outcome.lineage.facts) == 5
    assert len(outcome.lineage.assumptions) == 4


@pytest.mark.django_db
def test_missing_fx_rate_fails_only_that_method() -> None:
    estimate = EstimateFactory.create(currency="USD")
    _single_market(estimate)
    assert estimate.spec is not None
    plan = estimate.spec["method_plan"]
    inr = _fact("5000000000000", "money", currency="INR")
    plan["methods"].append(
        {
            "method": "published",
            "formula_id": "published.v1",
            "inputs": {"published_value": _f(inr)},
        }
    )
    _set_plan(estimate, plan)

    outcome = run_calculation(estimate)

    assert any("no fx rate INR→USD" in p for p in outcome.problems)
    failed = MethodRun.objects.get(estimate=estimate, method="published")
    assert failed.status == "insufficient_data" and "fx rate" in failed.notes
    assert outcome.lineage is not None and outcome.lineage.ok


@pytest.mark.django_db
def test_method_runs_store_why_a_method_has_no_weight() -> None:
    estimate = EstimateFactory.create(currency="USD")
    _single_market(estimate)
    assert estimate.spec is not None
    plan = estimate.spec["method_plan"]
    far = _fact("900000000000", "money", currency="USD", tier="D")  # a web figure, tier D
    _assume(estimate, "published_share", "percent", 50, 60, 70)
    plan["methods"].append(
        {
            "method": "published",
            "formula_id": "published.v1",
            "geography": "US",
            "inputs": {"published_value": _f(far), "scope_adjustment": _a("published_share")},
        }
    )
    _set_plan(estimate, plan)

    outcome = run_calculation(estimate)

    published = MethodRun.objects.get(estimate=estimate, method="published")
    assert published.weight == 0 and "tier D" in published.notes
    assert not MethodRun.objects.get(estimate=estimate, method="bottom_up").notes.count("tier D")
    assert outcome.lineage is not None and outcome.lineage.ok


@pytest.mark.django_db
def test_range_spans_methods_that_carry_weight_and_disagree() -> None:
    estimate = EstimateFactory.create(currency="USD")
    _single_market(estimate)
    assert estimate.spec is not None
    plan = estimate.spec["method_plan"]
    # Top-down 10x higher than bottom-up: both tier A, so both keep their weight.
    big = _fact("600000000000", "money", currency="USD")
    plan["methods"][1]["inputs"]["parent_market"] = _f(big)
    _set_plan(estimate, plan)
    share = _assume(estimate, "sam_share_geography", "percent", 40, 50, 60)
    SamSegment.objects.create(
        estimate=estimate, dimension="geography", values=["US-CA"], share_assumption=share
    )

    outcome = run_calculation(estimate)

    tam = outcome.results["TAM"]
    runs = {r.method: r for r in MethodRun.objects.filter(estimate=estimate, measure="TAM")}
    assert tam.value_low <= min(r.value_low for r in runs.values() if r.value_low is not None)
    assert tam.value_high >= max(r.value_high for r in runs.values() if r.value_high is not None)
    assert all("range spans all of them" in r.notes for r in runs.values())
    blend = CalcNode.objects.get(
        estimate=estimate, revision=outcome.revision, key="tam.triangulated"
    )
    assert blend.formula_id == "blend.v2"
    assert outcome.lineage is not None and outcome.lineage.ok


@pytest.mark.django_db
def test_tier_d_only_plan_raises_insufficient_evidence() -> None:
    estimate = EstimateFactory.create()
    _single_market(estimate, tier="D")

    with pytest.raises(InsufficientEvidence):
        run_calculation(estimate)

    estimate.refresh_from_db()
    assert estimate.current_revision == 0
    assert not MethodRun.objects.filter(estimate=estimate).exists()


# --- SAM and SOM -----------------------------------------------------------------------------


@pytest.mark.django_db
def test_sam_and_som_from_settings() -> None:
    estimate = EstimateFactory.create()
    _single_market(estimate)
    share = _assume(estimate, "sam_share_geography", "percent", 40, 50, 60)
    SamSegment.objects.create(
        estimate=estimate, dimension="geography", values=["US-CA"], share_assumption=share
    )
    segment_buyers = _fact(5000, label="Clinics in served states")
    assert estimate.spec is not None
    plan = estimate.spec["method_plan"]
    plan["sam"] = [
        {
            "method": "bottom_up",
            "formula_id": "sam.bottom_up.v1",
            "geography": "US",
            "inputs": {
                "segment_buyers": _f(segment_buyers),
                "adoption_share": _a("adoption"),
                "annual_spend": _a("spend"),
            },
        }
    ]
    _set_plan(estimate, plan)
    SomSetting.objects.create(
        estimate=estimate,
        horizon_years=4,
        share_assumption=_assume(estimate, "som_share", "percent", 5, 10, 15),
        conversion_assumption=_assume(estimate, "som_conversion_rate", "percent", 10, 20, 30),
        revenue_per_customer_assumption=_assume(
            estimate, "som_revenue_per_customer", "money", 800, 1000, 1200, currency="USD"
        ),
    )

    started = time.perf_counter()
    outcome = run_calculation(estimate)
    elapsed = time.perf_counter() - started

    assert outcome.problems == [], outcome.problems
    assert set(outcome.results) == {"TAM", "SAM", "SOM"}
    tam, sam, som = (outcome.results[m] for m in ("TAM", "SAM", "SOM"))
    nodes = {n.key: n for n in CalcNode.objects.filter(estimate=estimate, revision=1)}
    # The triangulated TAM is a traced blend.v1 node equal to the TAM result.
    blend = nodes["tam.triangulated"]
    assert blend.formula_id == "blend.v1"
    assert (blend.value_low, blend.value_base, blend.value_high) == (
        tam.value_low,
        tam.value_base,
        tam.value_high,
    )
    # SAM top-down = TAM × 50% (base); bottom-up = 5,000 × 80% × 4,000 = 16M: > 2× apart.
    assert nodes["sam.top_down"].value_base == tam.value_base * D("0.5")
    assert nodes["sam.bottom_up"].value_base == D("16000000")
    assert sam.divergence_flag and sam.divergence_driver
    # SOM top-down = SAM × 10%; bottom-up = 5,000 reachable × 20% × 1,000 = 1M.
    assert nodes["som.top_down"].value_base == (sam.value_base * D("0.1")).quantize(D("0.000001"))
    assert nodes["som.bottom_up"].value_base == D("1000000")
    assert som.horizon_years == 4 and sam.horizon_years is None
    routes = set(
        MethodRun.objects.filter(estimate=estimate, revision=1).values_list(
            "measure", "method", "route"
        )
    )
    assert routes == {
        ("TAM", "bottom_up", None),
        ("TAM", "top_down", None),
        ("SAM", "top_down", "top_down"),
        ("SAM", "bottom_up", "bottom_up"),
        ("SOM", "top_down", "top_down"),
        ("SOM", "bottom_up", "bottom_up"),
    }
    # A derived measure is never graded better than TAM.
    assert som.grade >= sam.grade >= tam.grade  # "D" > "A"
    assert outcome.lineage is not None and outcome.lineage.ok
    assert elapsed < 5  # target < 1 s; loose bound for a loaded CI machine


@pytest.mark.django_db
def test_sam_top_down_only_inherits_tam_grade() -> None:
    estimate = EstimateFactory.create()
    _single_market(estimate)
    share = _assume(estimate, "sam_share_size_class", "percent", 20, 25, 30)
    SamSegment.objects.create(
        estimate=estimate, dimension="size_class", values=["1-4"], share_assumption=share
    )
    SamSegment.objects.create(estimate=estimate, dimension="channel", values=["online"])

    outcome = run_calculation(estimate)

    assert outcome.results["SAM"].grade == outcome.results["TAM"].grade
    assert "SOM" not in outcome.results
    assert any("channel has no share assumption" in p for p in outcome.problems)


# --- recalculation ------------------------------------------------------------------------------


@pytest.mark.django_db
def test_recalculation_after_assumption_update_creates_a_new_revision() -> None:
    estimate = EstimateFactory.create()
    _single_market(estimate)
    first = run_calculation(estimate)
    adoption = Assumption.objects.get(estimate=estimate, key="adoption")

    update_assumption(
        adoption.pk,
        expected_version=1,
        low=D(30),
        base=D(40),
        high=D(50),
        rationale="Our sales team reports lower adoption.",
        user=estimate.created_by,
    )
    second = run_calculation(estimate)

    assert (first.revision, second.revision) == (1, 2)
    estimate.refresh_from_db()
    assert estimate.current_revision == 2
    assert second.results["TAM"].value_base < first.results["TAM"].value_base
    bottom_up = {
        r.revision: r.value_base
        for r in MethodRun.objects.filter(estimate=estimate, method="bottom_up")
    }
    assert bottom_up == {1: D("96000000"), 2: D("48000000")}
    versions = set(
        CalcInput.objects.filter(node__estimate=estimate, assumption=adoption).values_list(
            "node__revision", "assumption_version"
        )
    )
    assert versions == {(1, 1), (2, 2)}
    assert verify_lineage(estimate, 1).ok and verify_lineage(estimate, 2).ok


@pytest.mark.django_db
def test_a_user_edit_without_evidence_does_not_lift_the_grade() -> None:
    """The edit changes the number, not the evidence: unsupported assumptions stay guesses."""
    from apps.ledger.models import AssumptionOrigin

    estimate = EstimateFactory.create()
    _single_market(estimate)
    Assumption.objects.filter(estimate=estimate).update(origin=AssumptionOrigin.AGENT)
    before = run_calculation(estimate).results["TAM"]
    assert before.grade in ("C", "D")  # every method rests on guesses

    for key, (low, base, high) in {
        "adoption": (60, 85, 95),
        "software_share": ("0.2", "0.35", "0.5"),
        "spend": (3000, 4200, 6000),
    }.items():
        a = Assumption.objects.get(estimate=estimate, key=key)
        update_assumption(
            a.pk,
            expected_version=a.version,
            low=D(str(low)),
            base=D(str(base)),
            high=D(str(high)),
            rationale="Our own view, no source attached.",
            user=estimate.created_by,
        )
    after = run_calculation(estimate).results["TAM"]
    assert Assumption.objects.filter(estimate=estimate, origin=AssumptionOrigin.USER).count() == 3
    assert after.grade == before.grade  # unchanged by typing a number and a rationale


# --- property tests over the registered formulas ------------------------------------------------

_PROPERTY_SETTINGS = settings(max_examples=30, deadline=None)
FORMULAS = sorted(all_formulas())
# Formulas with a money input (fx.invert.v1 takes only a ratio).
MONEY_FORMULAS = sorted(
    fid for fid, f in all_formulas().items() if any(s.units == MONEY for s in f.inputs)
)


def _ranges(draw: Callable[..., Any], unit: frozenset[str], role: str = "") -> Range:
    top = 100 if unit == PERCENT else 10**6
    if role == "years":  # a whole number of years (growth_adjust.v1)
        years = sorted(draw(st.lists(st.integers(-10, 10), min_size=3, max_size=3)))
        return Range(D(years[0]), D(years[1]), D(years[2]))
    low, base, high = sorted(draw(st.lists(st.integers(0, top), min_size=3, max_size=3)))
    return Range(D(low), D(base), D(high))


def _inputs(draw: Callable[..., Any], formula: Formula) -> tuple[dict[str, list[Range]], set[str]]:
    """Ordered input ranges for a formula, and the roles that hold money."""
    if formula.id in ("blend.v1", "blend.v2"):
        weights = draw(st.lists(st.integers(0, 10), min_size=1, max_size=3))
        assume(sum(weights) > 0)
        roles = {blend_role(f"m{i}", D(w)): [_ranges(draw, MONEY)] for i, w in enumerate(weights)}
        return roles, set(roles)
    inputs: dict[str, list[Range]] = {}
    for spec in formula.inputs:
        if not spec.required and not draw(st.booleans()):
            continue
        count = draw(st.integers(1, 2)) if spec.multiple else 1
        inputs[spec.role] = [_ranges(draw, spec.units, spec.role) for _ in range(count)]
    return inputs, {s.role for s in formula.inputs if s.units == MONEY and s.role in inputs}


def _evaluate(formula: Formula, inputs: dict[str, list[Range]]) -> Range:
    try:
        return formula.fn(inputs)
    except ValueError:  # e.g. trade_flow with exports above production
        assume(False)
        raise


def test_property_tests_cover_the_expected_formulas() -> None:
    expected = {
        "bottom_up.v1",
        "top_down.v1",
        "supply_side.v1",
        "trade_flow.v1",
        "published.v1",
        "sam.top_down.v1",
        "sam.bottom_up.v1",
        "som.top_down.v1",
        "som.bottom_up.v1",
        "sum.v1",
        "blend.v1",
        "blend.v2",
        "fx.convert.v1",
        "fx.invert.v1",
        "growth_adjust.v1",
    }
    assert expected <= set(FORMULAS)
    assert "fx.convert.v1" in MONEY_FORMULAS  # scaling the amount scales the converted value


@pytest.mark.parametrize("formula_id", FORMULAS)
@_PROPERTY_SETTINGS
@given(data=st.data())
def test_formula_output_is_ordered_for_ordered_inputs(formula_id: str, data: Any) -> None:
    formula = all_formulas()[formula_id]
    inputs, _ = _inputs(data.draw, formula)
    result = _evaluate(formula, inputs)
    assert result.low <= result.base <= result.high
    assert result.low >= 0  # non-negative inputs never give a negative market


@pytest.mark.parametrize("formula_id", MONEY_FORMULAS)
@_PROPERTY_SETTINGS
@given(data=st.data(), k=st.integers(1, 1000))
def test_scaling_money_inputs_scales_the_output(formula_id: str, data: Any, k: int) -> None:
    formula = all_formulas()[formula_id]
    inputs, money_roles = _inputs(data.draw, formula)
    assert money_roles, f"{formula_id} has no money input"
    scaled = {
        role: [r.scale(D(k)) for r in ranges] if role in money_roles else ranges
        for role, ranges in inputs.items()
    }
    base = _evaluate(formula, inputs)
    result = _evaluate(formula, scaled)
    for attr in ("low", "base", "high"):
        expected = getattr(base, attr) * k  # Decimal rounding: compare to ~20 digits
        assert abs(getattr(result, attr) - expected) <= abs(expected) * D("1e-20") + D("1e-20")
