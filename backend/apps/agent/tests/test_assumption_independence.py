"""propose_assumptions.v3: assumptions must not be back-solved from a published figure, and a
number with no independent fact behind it is a visibly wide, low-confidence prior."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from apps.accounts.models import User
from apps.agent.llm.prompt_loader import render_prompt
from apps.agent.nodes import propose_assumptions
from apps.agent.state import AgentState, FactRef, MappingState, PlannedMethodState
from apps.estimates.models import Estimate
from apps.ledger.models import Assumption, Fact
from apps.sources.models import DataSource
from tests.factories import EstimateFactory, FactFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("sources")]

SPEC = {
    "product": "Packaged widgets",
    "buyer_type": "b2b",
    "buyer_description": "Widget retailers",
    "geographies": ["US"],
    "target_year": 2026,
    "currency": "USD",
    "search_terms": ["widgets"],
}
MAPPINGS = [
    MappingState(id="m1", geography="US", system="naics_2022", code="451110",
                 title="Widget retailers", confidence="0.9", is_niche=False),
]  # fmt: skip
PARENT = 100_000_000_000  # buyer-industry revenue
PUBLISHED = 500_000_000  # published market size (tier C)


def _plan(*methods: str) -> list[PlannedMethodState]:
    return [PlannedMethodState(method=m, formula_id=f"{m}.v1", rationale="") for m in methods]


def _fact(label: str, value: int, *, unit: str = "money", tier: str = "A", slug: str) -> Fact:
    fact: Fact = FactFactory.create(
        source=DataSource.objects.get(slug=slug), label=label, unit=unit,
        currency="USD" if unit == "money" else None, value=Decimal(value), tier=tier,
        period_label="2026", period_start=date(2026, 1, 1), period_end=date(2026, 12, 31),
    )  # fmt: skip
    return fact


@pytest.fixture
def world() -> dict[str, Any]:
    parent = _fact("Sales, value of shipments, or revenue, NAICS 451110, 2026", PARENT,
                   slug="census_econ")  # fmt: skip
    published = _fact("widget market size", PUBLISHED, tier="C", slug="published_research")
    price = _fact("Widgets cost about USD 40 a unit", 40, tier="D", slug="web_search")
    refs = [
        FactRef(id=str(parent.pk), geography="US", category="official", source="census_econ",
                code="451110"),
        FactRef(id=str(published.pk), geography="US", category="market_size",
                source="published_research", code=None),
        FactRef(id=str(price.pk), geography="US", category="price", source="web_search",
                code=None),
    ]  # fmt: skip
    return {"parent": parent, "published": published, "price": price, "facts": refs}


def _state(world: dict[str, Any]) -> AgentState:
    return AgentState(  # type: ignore[typeddict-item]
        spec=SPEC, method_plan=_plan("top_down", "published"), facts=world["facts"],
        mappings=MAPPINGS,
    )  # fmt: skip


def _a(key: str, low: str, base: str, high: str, why: str, **extra: Any) -> dict[str, Any]:
    return {"key": key, "label": key.replace("_", " "), "unit": "percent", "low": low,
            "base": base, "high": high, "rationale": why, **extra}  # fmt: skip


SCOPE = _a("scope_adjustment_us", "70", "85", "100", "Scope looks close to the product.")
# 0.425% of USD 100B = USD 425M = the published USD 500M × 85%: back-solved.
BACK_SOLVED = _a("buyer_spend_share_us", "0.3", "0.425", "0.5",
                 "The published market size implies about 0.425% of buyer revenue.")  # fmt: skip
INDEPENDENT = _a("buyer_spend_share_us", "0.05", "0.1", "0.2", "Typical small spend share.")


def _run(world: dict[str, Any], fake_llm: Any, analyst: User, *replies: Any) -> Any:
    fake_llm.add("propose_assumptions.v3", *replies)
    estimate: Estimate = EstimateFactory.create(created_by=analyst)
    out = propose_assumptions.run(estimate, _state(world))
    return estimate, out


def test_published_figures_are_not_shown_as_evidence(
    world: dict[str, Any], fake_llm: Any, analyst: User
) -> None:
    _run(world, fake_llm, analyst, {"assumptions": [SCOPE, INDEPENDENT]})

    [call] = fake_llm.calls
    evidence = call.variables["untrusted_evidence"]
    assert [e["category"] for e in evidence] == ["price"]
    assert str(world["published"].pk) not in str(call.variables["official_facts"])
    # The scope slot still names its figure so scope can be judged.
    scope = next(s for s in call.variables["slots"] if s["key"] == "scope_adjustment_us")
    assert "USD 500.0M" in scope["applies_to"]
    system = render_prompt("propose_assumptions.v3", call.variables).system
    assert "NO CIRCULARITY" in system and "UNANCHORED PRIORS" in system


def test_back_solved_share_is_rejected_then_replaced(
    world: dict[str, Any], fake_llm: Any, analyst: User
) -> None:
    estimate, out = _run(
        world, fake_llm, analyst,
        {"assumptions": [SCOPE, BACK_SOLVED]},
        {"assumptions": [INDEPENDENT]},
    )  # fmt: skip

    assert out.detail["retried"] == ["buyer_spend_share_us"]
    [flag] = out.detail["circular"]
    assert flag["key"] == "buyer_spend_share_us" and flag["attempt"] == "1"
    assert "circular" in flag["reason"] and "within" in flag["reason"]
    # The retry saw why, and was not shown any published figure.
    retry = fake_llm.calls[1]
    assert "circular" in retry.variables["feedback"][0]["reason"]
    assert [s["key"] for s in retry.variables["slots"]] == ["buyer_spend_share_us"]
    assert out.detail["missing"] == [] and out.detail["circular_dropped"] == []
    a = Assumption.objects.get(estimate=estimate, key="buyer_spend_share_us")
    assert a.value_base == Decimal("0.1")
    # No independent fact: marked as a prior and widened to at least 3x.
    assert a.rationale.startswith("Unanchored prior:") and a.value_high / a.value_low >= 3
    assert "buyer_spend_share_us" in out.detail["unanchored"]


def test_still_circular_after_retry_leaves_the_slot_missing(
    world: dict[str, Any], fake_llm: Any, analyst: User
) -> None:
    estimate, out = _run(
        world, fake_llm, analyst,
        {"assumptions": [SCOPE, BACK_SOLVED]},
        {"assumptions": [BACK_SOLVED]},
    )  # fmt: skip

    assert out.detail["missing"] == ["buyer_spend_share_us"]
    assert out.detail["circular_dropped"] == ["buyer_spend_share_us"]
    assert [c["attempt"] for c in out.detail["circular"]] == ["1", "2"]
    assert any("still circular" in n for n in out.detail["selection_notes"])
    assert not Assumption.objects.filter(estimate=estimate, key="buyer_spend_share_us").exists()
    # calculate then drops top_down (no share); the published method has its own assumption.
    from apps.agent.nodes.calculate import build_method_plan

    plan, notes = build_method_plan(
        out.update["selection"], set(out.update["assumption_keys"]), ["US"]
    )
    assert [m["method"] for m in plan["methods"]] == ["published"]
    assert any("buyer_spend_share_us missing" in n for n in notes)


def test_model_declaring_derivation_from_the_published_figure_is_circular(
    world: dict[str, Any], fake_llm: Any, analyst: User
) -> None:
    far = _a("buyer_spend_share_us", "0.01", "0.02", "0.05", "Scaled from the report.",
             derived_from_published=True)  # fmt: skip
    _, out = _run(world, fake_llm, analyst, {"assumptions": [SCOPE, far]}, {"assumptions": []})

    assert out.detail["missing"] == ["buyer_spend_share_us"]
    assert "derived from a published market figure" in out.detail["circular"][0]["reason"]


def test_coincidence_with_an_independent_fact_is_kept_with_a_note(
    world: dict[str, Any], fake_llm: Any, analyst: User
) -> None:
    anchored = {**BACK_SOLVED, "rationale": "Typical spend share for this kind of product.",
                "supporting_fact_ids": [str(world["price"].pk)]}  # fmt: skip
    estimate, out = _run(world, fake_llm, analyst, {"assumptions": [SCOPE, anchored]})

    assert out.detail["circular"] == [] and out.detail["unanchored"] == ["scope_adjustment_us"]
    a = Assumption.objects.get(estimate=estimate, key="buyer_spend_share_us")
    assert "within" in a.rationale and "independent fact supports" in a.rationale
    assert list(a.supporting_facts.values_list("pk", flat=True)) == [world["price"].pk]
    assert out.detail["near_published"] == ["buyer_spend_share_us"]


def test_citing_the_value_a_share_multiplies_does_not_anchor_it(
    world: dict[str, Any], fake_llm: Any, analyst: User
) -> None:
    ids = [str(world["parent"].pk), str(world["published"].pk)]
    cited = {**INDEPENDENT, "supporting_fact_ids": ids}
    estimate, out = _run(world, fake_llm, analyst, {"assumptions": [SCOPE, cited]})

    assert "buyer_spend_share_us" in out.detail["unanchored"]
    a = Assumption.objects.get(estimate=estimate, key="buyer_spend_share_us")
    assert a.supporting_facts.count() == 0
    assert "2 cited fact(s) not counted as support" in a.rationale
    assert a.rationale.startswith("Unanchored prior:")


def test_prior_widening_is_three_times_and_keeps_bounds() -> None:
    from apps.agent.llm.schemas import AssumptionProposal

    p = AssumptionProposal(
        key="share_x", label="Share x", unit="percent", low=Decimal("1.5"), base=Decimal("2"),
        high=Decimal("3"), rationale="A guess with no supporting evidence.",
    )  # fmt: skip
    wide = propose_assumptions.widen_unanchored(p, None, anchored=False)
    assert wide.high / wide.low >= 3 and wide.low < p.low and wide.high > p.high
    assert propose_assumptions.widen_unanchored(p, None, anchored=True) == p
    marked = propose_assumptions.mark_unanchored(wide)
    assert marked.rationale.startswith("Unanchored prior:")
    assert propose_assumptions.mark_unanchored(marked) == marked


def test_widened_bounds_are_rounded_to_three_significant_figures() -> None:
    from decimal import Decimal

    from apps.agent.nodes.propose_assumptions import _round_sig

    assert _round_sig(Decimal("51.9615")) == Decimal("52.0")
    assert _round_sig(Decimal("0.05")) == Decimal("0.0500")
    assert _round_sig(Decimal("1234.5678")) == Decimal("1230")
    assert _round_sig(Decimal("0")) == Decimal("0")
