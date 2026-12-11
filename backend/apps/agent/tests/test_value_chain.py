"""One value-chain stage per product: seller codes that are layers of the same chain (maker,
wholesaler, retailer) are not summed, same-stage codes still are, and every exclusion is
explained in the selection notes (fake LLM, no network)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from apps.accounts.models import User
from apps.agent.llm.schemas import CodeChoice, MarketSpec
from apps.agent.nodes import map_codes, value_chain
from apps.agent.nodes.binding import select
from apps.agent.state import FactRef, MappingState, PlannedMethodState
from apps.ledger.models import Fact
from apps.sources.models import DataSource
from apps.taxonomy.models import ClassificationSystem, IndustryCode
from tests.factories import EstimateFactory, FactFactory

SYSTEM = "naics_2022"
PLAN = [PlannedMethodState(method="supply_side", formula_id="supply_side.v1", rationale="")]
SPEC = MarketSpec.model_validate(
    {"product": "gadget", "buyer_type": "b2b", "buyer_description": "gadget users",
     "geographies": ["US"], "target_year": 2026, "currency": "USD"}
)  # fmt: skip
B2C = MarketSpec.model_validate({**SPEC.model_dump(), "buyer_type": "b2c"})


# --- the pure rule -------------------------------------------------------------------------


def _code(code: str, title: str, stage: str | None = None) -> value_chain.SellerCode:
    return value_chain.describe(code, title, stage)


def test_earliest_stage_wins_and_the_note_names_both_sides() -> None:
    codes = [
        _code("A1", "Gadget manufacturing", "producer"),
        _code("B1", "Gadget wholesalers", "distributor"),
        _code("C1", "Gadget retailers", "retailer"),
        _code("D1", "Gadget installation", "service"),
    ]
    kept, excluded, note = value_chain.one_stage(codes)
    assert [c.code for c in kept] == ["A1"]
    assert [c.code for c in excluded] == ["B1", "C1", "D1"]
    assert note and "B1 Gadget wholesalers" in note and "A1 Gadget manufacturing" in note
    assert "counted twice" in note


def test_same_stage_codes_are_all_kept() -> None:
    codes = [_code("A1", "Gadget parts", "producer"), _code("A2", "Gadget assembly", "producer")]
    kept, excluded, note = value_chain.one_stage(codes)
    assert len(kept) == 2 and excluded == [] and note is None


def test_without_a_producer_the_earliest_trade_stage_is_used() -> None:
    codes = [_code("C1", "Retailers", "retailer"), _code("B1", "Wholesalers", "distributor")]
    kept, _, _ = value_chain.one_stage(codes)
    assert [c.code for c in kept] == ["B1"]


def test_untagged_codes_fall_back_to_the_title_then_to_unspecified() -> None:
    assert _code("B1", "Merchant Wholesalers, Durable Goods").stage == "distributor"
    assert _code("C1", "Pet and Pet Supplies Retailers").stage == "retailer"
    assert _code("C1", "Pet and Pet Supplies Retailers").inferred
    plain = _code("A1", "Other manufacturing")
    assert plain.stage == value_chain.UNSPECIFIED and not plain.inferred
    # Unspecified ranks with the producer stage: it is not shown to resell anything.
    kept, excluded, _ = value_chain.one_stage([plain, _code("C1", "Retail trade")])
    assert [c.code for c in kept] == ["A1"] and [c.code for c in excluded] == ["C1"]
    # An explicit tag beats the title.
    assert _code("W1", "Wholesale services", "producer").stage == "producer"


# --- supply_side binding -------------------------------------------------------------------


def _fact(code: str, title: str, value: str) -> tuple[Fact, FactRef]:
    fact: Fact = FactFactory.create(
        source=DataSource.objects.get(slug="census_econ"), unit="money", currency="USD",
        label=f"Sales, value of shipments, or revenue, 2022 NAICS {code} {title}, 2022",
        value=Decimal(value), period_label="2022", period_start=date(2022, 1, 1),
        period_end=date(2022, 12, 31),
    )  # fmt: skip
    ref = FactRef(
        id=str(fact.pk), geography="US", category="official", source="census_econ", code=code
    )
    return fact, ref


def _mapping(code: str, title: str) -> MappingState:
    return MappingState(
        id=code, geography="US", system=SYSTEM, code=code, title=title, confidence="0.9",
        is_niche=True,
    )  # fmt: skip


@pytest.fixture
def world(sources: None) -> dict[str, Any]:
    maker, maker_ref = _fact("3391", "Gadget Manufacturing", "100")
    maker2, maker2_ref = _fact("3392", "Gadget Parts Manufacturing", "50")
    dealer, dealer_ref = _fact("4234", "Gadget Merchant Wholesalers", "300")
    shop, shop_ref = _fact("4599", "Gadget Retailers", "40")
    return {
        "facts": {"maker": maker, "maker2": maker2, "dealer": dealer, "shop": shop},
        "refs": [maker_ref, maker2_ref, dealer_ref, shop_ref],
        "mappings": [
            _mapping("3391", "Gadget Manufacturing"),
            _mapping("3392", "Gadget Parts Manufacturing"),
            _mapping("4234", "Gadget Merchant Wholesalers"),
            _mapping("4599", "Gadget Retailers"),
        ],
    }


def _supplier_ids(selection: Any) -> set[str]:
    [draft] = selection.drafts
    return set(draft["facts"]["supplier_revenue"])


@pytest.mark.django_db
def test_supply_side_counts_only_the_producer_stage(world: dict[str, Any]) -> None:
    f = world["facts"]
    stages = {
        "US:3391": "producer", "US:3392": "producer",
        "US:4234": "distributor", "US:4599": "retailer",
    }  # fmt: skip
    selection = select(SPEC, PLAN, world["refs"], world["mappings"], stages=stages)

    # Two producer industries are complementary: both are summed; the resale layers are not.
    assert _supplier_ids(selection) == {str(f["maker"].pk), str(f["maker2"].pk)}
    [note] = selection.notes
    assert note.startswith("supply_side US:")
    assert "4234 Gadget Merchant Wholesalers (distributor)" in note
    assert "4599 Gadget Retailers (retailer)" in note
    slot = selection.slots["vertical_share_us"]
    assert "(distributor)" not in slot["label"] and "Wholesalers" not in slot["label"]
    assert "4234 Gadget Merchant Wholesalers" in slot["purpose"]
    assert slot["implied_value"].startswith("TAM = USD 150")  # 100 + 50, not 490
    assert slot["applies_to"].count("USD") == 2


@pytest.mark.django_db
def test_consumer_market_uses_the_same_rule(world: dict[str, Any]) -> None:
    stages = {"US:3391": "producer", "US:4599": "retailer"}
    selection = select(B2C, PLAN, world["refs"], world["mappings"][:1] + world["mappings"][3:],
                       stages=stages)  # fmt: skip
    assert _supplier_ids(selection) == {str(world["facts"]["maker"].pk)}
    assert any("4599" in n for n in selection.notes)


@pytest.mark.django_db
def test_untagged_mappings_are_still_deduplicated_by_title(world: dict[str, Any]) -> None:
    """User-added or older mappings carry no stage: wholesale/retail titles are not summed."""
    selection = select(SPEC, PLAN, world["refs"], world["mappings"])
    f = world["facts"]
    assert _supplier_ids(selection) == {str(f["maker"].pk), str(f["maker2"].pk)}
    assert "(distributor, from its title)" in selection.notes[0]


@pytest.mark.django_db
def test_a_stage_without_revenue_data_does_not_block_the_method(world: dict[str, Any]) -> None:
    """The producer code has no revenue fact: the next stage is used, and said so."""
    refs = [r for r in world["refs"] if r["code"] in ("4234", "4599")]
    stages = {"US:3391": "producer", "US:4234": "distributor", "US:4599": "retailer"}
    selection = select(SPEC, PLAN, refs, world["mappings"], stages=stages)
    assert _supplier_ids(selection) == {str(world["facts"]["dealer"].pk)}
    assert "4599" in selection.notes[0]


@pytest.mark.django_db
def test_single_stage_leaves_no_note(world: dict[str, Any]) -> None:
    stages = {"US:3391": "producer", "US:3392": "producer"}
    selection = select(SPEC, PLAN, world["refs"][:2], world["mappings"][:2], stages=stages)
    assert selection.notes == []
    assert len(_supplier_ids(selection)) == 2


# --- map_codes keeps the stages -----------------------------------------------------------


@pytest.fixture
def naics_codes() -> dict[str, IndustryCode]:
    system, _ = ClassificationSystem.objects.get_or_create(
        slug=SYSTEM,
        defaults={"name": "NAICS 2022", "version": "2022", "source_url": "https://example.org"},
    )
    titles = {"3391": "Gadget manufacturing", "4234": "Gadget wholesalers"}
    return {
        c: IndustryCode.objects.create(system=system, code=c, title=t, level=4)
        for c, t in titles.items()
    }


def _choice(code: str, role: str, stage: str | None) -> dict[str, Any]:
    return {
        "system": SYSTEM, "code": code, "role": role, "confidence": "0.8", "stage": stage,
    }  # fmt: skip


def test_schema_stage_is_optional_and_validated() -> None:
    base = {"system": SYSTEM, "code": "3391", "confidence": "0.5"}
    assert CodeChoice.model_validate(base).stage is None
    assert CodeChoice.model_validate({**base, "stage": "retailer"}).stage == "retailer"
    with pytest.raises(ValueError):
        CodeChoice.model_validate({**base, "stage": "reseller of everything"})


@pytest.mark.django_db
def test_map_codes_stores_seller_stages_and_drops_buyer_stage(
    naics_codes: dict[str, IndustryCode], fake_llm: Any, analyst: User
) -> None:
    estimate = EstimateFactory.create(created_by=analyst, question="How big is the gadget market?")
    fake_llm.add(
        "map_codes.v3",
        {
            "geography": "US",
            "buyers_defined_by_industry": False,
            "choices": [
                _choice("3391", "seller", "producer"),
                _choice("4234", "seller", "distributor"),
                _choice("3391", "buyer", "producer"),  # rejected: buyers not defined by industry
            ],
        },
    )
    state = {"estimate_id": str(estimate.pk), "spec": SPEC.model_dump(mode="json")}
    output = map_codes.run(estimate, state)  # type: ignore[arg-type]
    estimate.refresh_from_db()
    assert (estimate.spec or {})[map_codes.STAGES_KEY] == {
        "US:3391": "producer",
        "US:4234": "distributor",
    }
    assert output.detail["geographies"]["US"]["stages"] == {
        "3391": "producer",
        "4234": "distributor",
    }
