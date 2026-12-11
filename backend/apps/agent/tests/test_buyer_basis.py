"""A spend per household must not be multiplied by a head count of persons (pet food overshoot):
the bottom-up slot carries the buyer basis and propose_assumptions rejects a mismatched spend,
asks once more with the reason, and leaves the slot missing when it is still wrong."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from apps.accounts.models import User
from apps.agent.llm.schemas import AssumptionProposal
from apps.agent.nodes import binding, propose_assumptions
from apps.agent.state import AgentState, FactRef, PlannedMethodState
from apps.ledger.models import Assumption, Fact
from apps.sources.models import DataSource
from tests.factories import EstimateFactory, FactFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("sources")]

SPEC = {
    "product": "Pet food",
    "buyer_type": "b2c",
    "buyer_description": "Households",
    "geographies": ["US"],
    "target_year": 2026,
    "currency": "USD",
    "search_terms": ["pet food"],
}


def _proposal(label: str, rationale: str, **extra: Any) -> AssumptionProposal:
    return AssumptionProposal.model_validate(
        {"key": "annual_spend_us", "label": label, "unit": "money", "currency": "USD",
         "low": "100", "base": "200", "high": "400", "rationale": rationale, **extra}
    )  # fmt: skip


# --- the check itself (no database) ------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "rationale"),
    [
        ("Annual spend per household on pet food, US", "Consumer survey average."),
        ("Annual spend on pet food, US", "The average household spends about USD 730 a year."),
        ("Pet food spend, US", "Household spending on pet food is USD 730 per household."),
    ],
)
def test_household_spend_on_persons_is_a_mismatch(label: str, rationale: str) -> None:
    reason = propose_assumptions._basis_conflict(_proposal(label, rationale), "persons")
    assert reason is not None and reason.startswith("basis mismatch")
    assert "PERSONS" in reason and "per household" in reason


@pytest.mark.parametrize(
    ("label", "rationale"),
    [
        ("Annual spend per person on pet food, US", "Survey of per capita spend."),
        ("Annual spend per buyer on pet food, US", "Typical consumer spend, no basis stated."),
        # A household figure converted to a person figure shows its working: accepted.
        (
            "Annual spend on pet food, US",
            "USD 730 per household, divided by 2.5 people per household.",
        ),
        ("Annual spend on pet food, US", "Per household spend of USD 730 ÷ household size 2.5."),
        ("Annual spend on pet food, US", "Per household USD 730 is about USD 290 per person."),
    ],
)
def test_person_basis_and_converted_figures_pass(label: str, rationale: str) -> None:
    assert propose_assumptions._basis_conflict(_proposal(label, rationale), "persons") is None


def test_person_spend_on_households_and_businesses_is_a_mismatch() -> None:
    per_person = _proposal("Annual spend per person on pet food", "Per capita figure.")
    assert propose_assumptions._basis_conflict(per_person, "households") is not None
    assert propose_assumptions._basis_conflict(per_person, "businesses") is not None
    assert propose_assumptions._basis_conflict(per_person, "persons") is None
    per_firm = _proposal("Annual spend per company on software", "Typical company budget.")
    assert propose_assumptions._basis_conflict(per_firm, "businesses") is None
    assert propose_assumptions._basis_conflict(per_firm, "persons") is not None
    # A business basis is not tripped by the person-conversion wording.
    divided = _proposal("Annual spend on software", "Budget divided by 4 sites, per company.")
    assert propose_assumptions._basis_conflict(divided, "businesses") is None


def test_check_only_applies_to_money_slots_with_a_known_basis() -> None:
    slot = {"key": "annual_spend_us", "unit": "money", "currency": "USD", "label": "x"}
    household = _proposal("Annual spend per household", "Consumer survey.")
    assert propose_assumptions._check(household, slot) is None  # basis unknown: not judged
    assert propose_assumptions._check(household, {**slot, "buyer_basis": "persons"}) is not None


# --- end to end with a fake LLM ----------------------------------------------------------------


@pytest.fixture
def world() -> dict[str, Any]:
    population: Fact = FactFactory.create(
        source=DataSource.objects.get(slug="census_econ"),
        label="Population, total, United States, 2025",
        unit="persons", currency=None, value=Decimal(340_000_000), period_label="2025",
        period_start=date(2025, 1, 1), period_end=date(2025, 12, 31),
    )  # fmt: skip
    ref = FactRef(id=str(population.pk), geography="US", category="official",
                  source="census_econ", code="00")  # fmt: skip
    return {"population": population, "facts": [ref]}


def _state(world: dict[str, Any]) -> AgentState:
    plan = [PlannedMethodState(method="bottom_up", formula_id="bottom_up.v1", rationale="")]
    return AgentState(  # type: ignore[typeddict-item]
        spec=SPEC, method_plan=plan, facts=world["facts"], mappings=[],
    )  # fmt: skip


def _spend(label: str, why: str) -> dict[str, Any]:
    return {"key": "annual_spend_us", "label": label, "unit": "money", "currency": "USD",
            "low": "150", "base": "290", "high": "450", "rationale": why}  # fmt: skip


ADOPTION = {
    "key": "adoption_share_us", "label": "Share of persons with a pet", "unit": "percent",
    "low": "40", "base": "55", "high": "70", "rationale": "Pet ownership survey.",
}  # fmt: skip
PER_HOUSEHOLD = _spend("Annual spend per household on pet food, US", "Survey of household spend.")
PER_PERSON = _spend("Annual spend per person on pet food, US", "Household figure divided by 2.5.")


def test_slot_exposes_the_buyer_basis(world: dict[str, Any]) -> None:
    from apps.agent.llm.schemas import MarketSpec

    selection = binding.select(
        MarketSpec.model_validate(SPEC), _state(world)["method_plan"], world["facts"], []
    )
    assert selection.slots["annual_spend_us"]["buyer_basis"] == "persons"
    assert "buyer_basis" not in selection.slots["adoption_share_us"]


def test_household_spend_is_rejected_then_replaced(
    world: dict[str, Any], fake_llm: Any, analyst: User
) -> None:
    fake_llm.add(
        "propose_assumptions.v3",
        {"assumptions": [PER_HOUSEHOLD, ADOPTION]},
        {"assumptions": [PER_PERSON]},
    )
    estimate = EstimateFactory.create(created_by=analyst)
    out = propose_assumptions.run(estimate, _state(world))

    assert out.detail["retried"] == ["annual_spend_us"]
    [rejection] = out.detail["rejected"]
    assert rejection["key"] == "annual_spend_us" and "basis mismatch" in rejection["reason"]
    retry = fake_llm.calls[1]
    assert [s["key"] for s in retry.variables["slots"]] == ["annual_spend_us"]
    assert "basis mismatch" in retry.variables["feedback"][0]["reason"]
    assert out.detail["missing"] == []
    spend = Assumption.objects.get(estimate=estimate, key="annual_spend_us")
    assert spend.label == PER_PERSON["label"]


def test_still_mismatched_after_retry_leaves_the_slot_missing(
    world: dict[str, Any], fake_llm: Any, analyst: User
) -> None:
    fake_llm.add(
        "propose_assumptions.v3",
        {"assumptions": [PER_HOUSEHOLD, ADOPTION]},
        {"assumptions": [PER_HOUSEHOLD]},
    )
    estimate = EstimateFactory.create(created_by=analyst)
    out = propose_assumptions.run(estimate, _state(world))

    assert out.detail["missing"] == ["annual_spend_us"]
    assert [r["attempt"] for r in out.detail["rejected"]] == ["1", "2"]
    assert not Assumption.objects.filter(estimate=estimate, key="annual_spend_us").exists()
