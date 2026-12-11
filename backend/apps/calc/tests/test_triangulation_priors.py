"""Methods built on unanchored priors (agent guesses no independent fact supports) weigh less in
the triangulation than methods with anchored inputs, and the blend node (what lineage
recomputes) records exactly those weights."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from django.test import override_settings
from hypothesis import given
from hypothesis import strategies as st

from apps.calc.formulas.aggregate import blend_range, blend_role, blend_weight
from apps.calc.tests.test_engine import bottom_up, top_down
from apps.calc.triangulate import DEFAULTS, MethodOutcome, triangulate
from apps.estimates.models import CalcInput, CalcNode, MethodRun
from tests.factories import EstimateFactory

D = Decimal


def _agreeing() -> list[MethodOutcome]:
    return [MethodOutcome("bottom_up", bottom_up()), MethodOutcome("top_down", top_down())]


def _method(result: Any, name: str) -> Any:
    return next(m for m in result.methods if m.method == name)


def test_default_factor_is_one_half() -> None:
    assert D(str(DEFAULTS["unanchored_prior_weight"])) == D("0.5")


def test_unanchored_method_weighs_half_of_an_anchored_one() -> None:
    plain = triangulate(_agreeing(), target_year=2026)
    guessed = triangulate(_agreeing(), target_year=2026, unanchored={"top_down"})

    assert _method(plain, "top_down").raw_weight == _method(plain, "bottom_up").raw_weight
    assert _method(guessed, "top_down").raw_weight * 2 == _method(guessed, "bottom_up").raw_weight
    assert _method(guessed, "top_down").unanchored
    assert not _method(guessed, "bottom_up").unanchored
    assert _method(guessed, "top_down").weight < _method(guessed, "bottom_up").weight
    assert sum(m.weight for m in guessed.methods) == 1
    # The central value moves toward the anchored method (bottom-up, the higher one here).
    assert guessed.range.base > plain.range.base
    assert any("top-down weighted ×0.5" in n for n in guessed.notes)


def test_all_methods_unanchored_is_the_same_as_none() -> None:
    plain = triangulate(_agreeing(), target_year=2026)
    both = triangulate(_agreeing(), target_year=2026, unanchored={"top_down", "bottom_up"})
    assert both.range == plain.range
    assert [m.weight for m in both.methods] == [m.weight for m in plain.methods]
    assert not both.notes  # nothing was weighed differently, nothing to explain


def test_tier_d_stays_zero_whether_or_not_it_is_unanchored() -> None:
    outcomes = [
        MethodOutcome("bottom_up", bottom_up()),
        MethodOutcome("published", top_down(tier="D")),
    ]
    result = triangulate(outcomes, target_year=2026, unanchored={"published"})
    published = _method(result, "published")
    assert published.raw_weight == 0 and published.weight == 0
    assert published.exclusion and "tier D" in published.exclusion
    assert result.range == _method(result, "bottom_up").range


def test_factor_is_configurable(settings: Any) -> None:
    settings.CALC_TRIANGULATION = {"unanchored_prior_weight": "0.25"}
    result = triangulate(_agreeing(), target_year=2026, unanchored={"top_down"})
    assert _method(result, "bottom_up").raw_weight == _method(result, "top_down").raw_weight * 4

    settings.CALC_TRIANGULATION = {"unanchored_prior_weight": "1"}  # switched off
    off = triangulate(_agreeing(), target_year=2026, unanchored={"top_down"})
    assert _method(off, "bottom_up").raw_weight == _method(off, "top_down").raw_weight
    assert not off.notes


@given(
    unanchored=st.sets(st.sampled_from(["bottom_up", "top_down", "supply_side"])),
    factor=st.sampled_from(["0.1", "0.25", "0.5", "0.75", "1"]),
    scale=st.sampled_from([1, 2, 3]),
)
def test_blend_inputs_are_the_weights_the_triangulation_reports(
    unanchored: set[str], factor: str, scale: int
) -> None:
    """The weights a blend node would record (raw weights in the role names) recompute the very
    range the triangulation reports, with any down-weighting applied."""
    outcomes = [
        MethodOutcome("bottom_up", bottom_up()),
        MethodOutcome("top_down", top_down(60_000_000_000 * scale)),
        MethodOutcome("supply_side", top_down(60_000_000_000 * scale * 2)),
    ]
    with override_settings(CALC_TRIANGULATION={"unanchored_prior_weight": factor}):
        result = triangulate(outcomes, target_year=2026, unanchored=unanchored)

    recorded = {
        blend_role(m.method, m.raw_weight): [m.range] for m in result.methods if m.raw_weight > 0
    }
    items = [(blend_weight(role), ranges[0]) for role, ranges in recorded.items()]
    recomputed, widened = blend_range(items)
    assert recomputed.quantized() == result.range and widened == result.widened
    assert abs(sum((m.weight for m in result.methods), D(0)) - 1) < D("0.0001")
    for m in result.methods:
        assert m.unanchored == (m.method in unanchored)


# --- pipeline: stored blend inputs and lineage -------------------------------------------------


@pytest.mark.django_db
def test_pipeline_downweights_the_unanchored_method_and_lineage_agrees() -> None:
    from apps.calc.pipeline import run_calculation
    from apps.calc.tests.test_pipeline import _a, _assume, _f, _fact, _set_plan
    from apps.estimates.models import SamSegment
    from apps.ledger.models import Assumption

    estimate = EstimateFactory.create(currency="USD")
    clinics = _fact(30000, tier="A")
    receipts = _fact("60000000000", "money", currency="USD", tier="A")
    support = _fact(1, tier="A")  # an independent fact cited for the bottom-up inputs
    _assume(estimate, "adoption", "percent", 60, 80, 90, supporting_facts=[support])
    _assume(
        estimate, "spend", "money", 3000, 4000, 6000, currency="USD", supporting_facts=[support]
    )
    _assume(estimate, "software_share", "percent", "0.2", "0.3", "0.5")  # no fact: a prior
    assert Assumption.objects.filter(estimate=estimate, supporting_facts__isnull=True).count() == 1
    # A SAM segment makes the pipeline record the triangulated TAM as a blend node.
    share = _assume(
        estimate, "sam_share_geography", "percent", 40, 50, 60, supporting_facts=[support]
    )
    SamSegment.objects.create(
        estimate=estimate, dimension="geography", values=["US-CA"], share_assumption=share
    )
    _set_plan(
        estimate,
        {
            "methods": [
                {"method": "bottom_up", "formula_id": "bottom_up.v1", "geography": "US",
                 "inputs": {"buyers": _f(clinics), "adoption_share": _a("adoption"),
                            "annual_spend": _a("spend")}},
                {"method": "top_down", "formula_id": "top_down.v1", "geography": "US",
                 "inputs": {"parent_market": _f(receipts), "niche_share": _a("software_share")}},
            ]
        },
    )  # fmt: skip

    outcome = run_calculation(estimate)

    assert outcome.lineage is not None and outcome.lineage.ok, (
        outcome.lineage and outcome.lineage.problems
    )
    runs = {r.method: r for r in MethodRun.objects.filter(estimate=estimate, measure="TAM")}
    assert runs["top_down"].weight is not None and runs["bottom_up"].weight is not None
    assert abs(runs["top_down"].weight * 2 - runs["bottom_up"].weight) < D("0.0001")
    blend = CalcNode.objects.get(
        estimate=estimate, revision=outcome.revision, key="tam.triangulated"
    )
    roles = {
        i.role.split("@")[0]: D(i.role.split("@")[1]) for i in CalcInput.objects.filter(node=blend)
    }
    assert roles["bottom_up"] == roles["top_down"] * 2
    tam = outcome.results["TAM"]
    assert tam.value_base == blend.value_base
