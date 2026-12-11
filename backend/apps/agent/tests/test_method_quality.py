"""Method planning and binding quality: buyer vs seller industry, trade flow only for physical
goods, hard bounds on proposed shares (vertical veterinary-software example)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from apps.accounts.models import User
from apps.agent.llm.prompt_loader import render_prompt
from apps.agent.nodes import binding, deps, plan_methods, propose_assumptions
from apps.agent.nodes.calculate import build_method_plan
from apps.agent.state import AgentState, FactRef, MappingState, PlannedMethodState
from apps.estimates.models import Estimate
from apps.ledger.models import Fact
from apps.sources.models import DataSource
from tests.factories import EstimateFactory, FactFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("sources")]

SPEC = {
    "product": "Veterinary practice-management software",
    "buyer_type": "b2b",
    "buyer_description": "Veterinary clinics",
    "geographies": ["US"],
    "target_year": 2026,
    "currency": "USD",
    "search_terms": ["veterinary practice management software"],
}
MAPPINGS = [
    MappingState(id="m1", geography="US", system="naics_2022", code="541940",
                 title="Veterinary Services", confidence="0.9", is_niche=False),
    MappingState(id="m2", geography="US", system="naics_2022", code="513210",
                 title="Software Publishers", confidence="0.8", is_niche=True),
]  # fmt: skip


def _receipts(code: str, value: int) -> Fact:
    fact: Fact = FactFactory.create(
        source=DataSource.objects.get(slug="census_econ"),
        label=f"Sales, value of shipments, or revenue, NAICS {code}, 2022",
        unit="money", currency="USD", value=Decimal(value), period_label="2022",
        period_start=date(2022, 1, 1), period_end=date(2022, 12, 31),
    )  # fmt: skip
    return fact


def _refs(*pairs: tuple[Fact, str]) -> list[FactRef]:
    return [
        FactRef(id=str(f.pk), geography="US", category="official", source="census_econ", code=c)
        for f, c in pairs
    ]


def _plan(*methods: str) -> list[PlannedMethodState]:
    return [PlannedMethodState(method=m, formula_id=f"{m}.v1", rationale="") for m in methods]


@pytest.fixture
def world() -> dict[str, Any]:
    vet = _receipts("541940", 62_800_000_000)
    software = _receipts("513210", 555_000_000_000)
    return {"vet": vet, "software": software, "facts": _refs((vet, "541940"), (software, "513210"))}


def _spec() -> Any:
    from apps.agent.llm.schemas import MarketSpec

    return MarketSpec.model_validate(SPEC)


def test_top_down_binds_buyer_industry_and_supply_side_the_seller(world: dict[str, Any]) -> None:
    selection = binding.select(_spec(), _plan("top_down", "supply_side"), world["facts"], MAPPINGS)

    drafts = {d["method"]: d for d in selection.drafts}
    assert drafts["top_down"]["facts"] == {"parent_market": [str(world["vet"].pk)]}
    assert drafts["top_down"]["slots"] == [
        {"key": "buyer_spend_share_us", "role": "niche_share", "required": True}
    ]
    assert drafts["supply_side"]["facts"] == {"supplier_revenue": [str(world["software"].pk)]}
    assert drafts["supply_side"]["slots"][0]["key"] == "vertical_share_us"
    buyer = selection.slots["buyer_spend_share_us"]
    assert "Veterinary Services revenue spent on" in buyer["label"]
    assert buyer["applies_to"].startswith("USD 62.8B (")
    assert buyer["implied_value"] == "TAM = USD 62.8B × buyer_spend_share_us / 100"
    assert buyer["max_percent"] == binding.MAX_BUYER_SPEND_SHARE
    vertical = selection.slots["vertical_share_us"]
    assert "Software Publishers revenue made up by" in vertical["label"]
    assert vertical["applies_to"].startswith("USD 555.0B (")
    assert vertical["max_percent"] == binding.MAX_VERTICAL_SHARE


def test_top_down_never_falls_back_to_the_seller_industry(world: dict[str, Any]) -> None:
    facts = _refs((world["software"], "513210"))  # no buyer-industry revenue
    selection = binding.select(_spec(), _plan("top_down"), facts, MAPPINGS)
    assert selection.drafts == []
    assert any("top_down skipped: no official revenue of the buyer industry" in n
               for n in selection.notes)  # fmt: skip


SMB_SPEC = {
    **SPEC,
    "product": "Outsourced IT support services",
    "buyer_description": "small and medium-sized businesses",
}
# Only seller-industry codes: the buyers (SMBs) span every industry.
SELLER_ONLY = [
    MappingState(id="s1", geography="US", system="naics_2022", code="541512",
                 title="Computer Systems Design Services", confidence="0.9", is_niche=True),
]  # fmt: skip


def _count(code: str, value: int, label: str) -> Fact:
    fact: Fact = FactFactory.create(
        source=DataSource.objects.get(slug="census_cbp"),
        label=f"Establishments, NAICS {code} {label}, 2023",
        unit="count", currency=None, value=Decimal(value), period_label="2023",
        period_start=date(2023, 1, 1), period_end=date(2023, 12, 31),
    )  # fmt: skip
    return fact


def test_bottom_up_never_counts_sellers_as_buyers() -> None:
    from apps.agent.llm.schemas import MarketSpec

    spec = MarketSpec.model_validate(SMB_SPEC)
    sellers = _count("541512", 58_113, "Computer systems design services")
    facts = _refs((sellers, "541512"))
    selection = binding.select(spec, _plan("bottom_up"), facts, SELLER_ONLY)
    assert selection.drafts == []
    assert any("seller-industry establishments are not buyers" in n for n in selection.notes)

    # With the count of all businesses, that is the buyer pool (no niche share of it).
    everyone = _count("00", 8_361_342, "Total for all sectors")
    facts = _refs((sellers, "541512"), (everyone, binding.ALL_SECTORS_CODE))
    selection = binding.select(spec, _plan("bottom_up"), facts, SELLER_ONLY)
    [draft] = selection.drafts
    assert draft["facts"] == {"buyers": [str(everyone.pk)]}
    # Who the buyers are (segment) and whether they buy (adoption) are separate numbers.
    assert {s["key"]: (s["role"], s["required"]) for s in draft["slots"]} == {
        "annual_spend_us": ("annual_spend", True),
        "adoption_share_us": ("adoption_share", True),
        "segment_share_us": ("niche_share", True),
    }
    segment = selection.slots["segment_share_us"]
    assert segment["label"].endswith("are small and medium-sized businesses")
    assert "not companies" in segment["purpose"]
    adoption = selection.slots["adoption_share_us"]
    assert adoption["label"].startswith("Share of small and medium-sized businesses that buy")


def test_sam_segment_repeating_the_market_definition_is_dropped() -> None:
    from apps.agent.nodes.parse_question import drop_redundant_segments

    spec: dict[str, Any] = {
        "product": "Outsourced IT support services",
        "buyer_description": "Small and medium-sized businesses (SMBs) in the United States",
        "sam_segments": [
            {"dimension": "size_class", "values": ["small and medium-sized businesses (SMBs)"]},
            {"dimension": "geography", "values": ["US-CA"]},
        ],
    }
    dropped = drop_redundant_segments(spec)
    assert [s["dimension"] for s in dropped] == ["size_class"]
    assert [s["dimension"] for s in spec["sam_segments"]] == ["geography"]


def test_trade_flow_is_dropped_without_goods_or_hs_trade_data(world: dict[str, Any]) -> None:
    # Services and software: not a physical good.
    selection = binding.select(_spec(), _plan("trade_flow"), world["facts"], MAPPINGS)
    assert selection.drafts == [] and "trade_share_us" not in selection.slots
    assert any("trade_flow skipped: not a physical good" in n for n in selection.notes)

    # A goods-producing code with production but no HS-coded imports or exports.
    shipments = _receipts("334111", 30_000_000_000)
    goods = [MappingState(id="m3", geography="US", system="naics_2022", code="334111",
                          title="Electronic Computer Manufacturing", confidence="0.9",
                          is_niche=True)]  # fmt: skip
    selection = binding.select(_spec(), _plan("trade_flow"), _refs((shipments, "334111")), goods)
    assert selection.drafts == []
    assert any("no HS-coded import or export" in n for n in selection.notes)

    # calculate refuses a trade_flow draft without trade facts even with a share.
    slot = {"key": "trade_share_us", "role": "product_share", "required": True}
    draft = {"method": "trade_flow", "formula_id": "trade_flow.v1", "geography": "US",
             "facts": {"production": [str(shipments.pk)]}, "slots": [slot]}  # fmt: skip
    plan, notes = build_method_plan([draft], {"trade_share_us"}, ["US"])
    assert plan["methods"] == [] and "physical goods only" in notes[0]

    assert binding.goods_producing("naics_2022", "334111")
    assert binding.goods_producing("nace_r2_1", "10.11")
    assert not binding.goods_producing("naics_2022", "513210")
    assert not binding.goods_producing("nic_2008", "62011")


def test_plan_methods_drops_trade_flow_for_services(
    fake_llm: Any, analyst: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(deps, "available_connectors", lambda: {"census_econ", "comtrade"})
    fake_llm.add(
        "plan_methods.v1",
        {"methods": [{"method": "bottom_up", "formula_id": "bottom_up.v1"},
                     {"method": "trade_flow", "formula_id": "trade_flow.v1"}]},
    )  # fmt: skip
    estimate: Estimate = EstimateFactory.create(created_by=analyst)
    out = plan_methods.run(estimate, AgentState(spec=SPEC, mappings=MAPPINGS))  # type: ignore[typeddict-item]
    assert [p["method"] for p in out.update["method_plan"]] == ["bottom_up", "published"]
    assert "physical goods only" in out.detail["dropped"][0]


def _share(key: str, low: str, base: str, high: str) -> dict[str, Any]:
    return {"key": key, "label": key.replace("_", " "), "unit": "percent", "low": low,
            "base": base, "high": high,
            "rationale": "Share of revenue spent on this software."}  # fmt: skip


def test_out_of_bounds_shares_are_rejected_retried_then_dropped(
    world: dict[str, Any], fake_llm: Any, analyst: User
) -> None:
    fake_llm.add(
        "propose_assumptions.v3",
        {"assumptions": [_share("buyer_spend_share_us", "10", "20", "30"),
                         _share("vertical_share_us", "0.05", "0.1", "0.3")]},
        {"assumptions": [_share("buyer_spend_share_us", "5", "8", "15")]},
    )  # fmt: skip
    estimate: Estimate = EstimateFactory.create(created_by=analyst)
    state = AgentState(  # type: ignore[typeddict-item]
        spec=SPEC, method_plan=_plan("top_down", "supply_side"), facts=world["facts"],
        mappings=MAPPINGS,
    )  # fmt: skip

    out = propose_assumptions.run(estimate, state)

    assert out.detail["created"] == ["vertical_share_us"]
    assert out.detail["retried"] == ["buyer_spend_share_us"]
    reasons = [r for r in out.detail["rejected"] if r["key"] == "buyer_spend_share_us"]
    assert [r["attempt"] for r in reasons] == ["1", "2"]
    assert all("out of bounds" in r["reason"] for r in reasons)
    assert out.detail["missing"] == ["buyer_spend_share_us"]
    # The model saw the magnitude it multiplies, and the retry saw why it was rejected.
    first, retry = [c for c in fake_llm.calls if c.prompt_id == "propose_assumptions.v3"]
    slot = next(s for s in first.variables["slots"] if s["key"] == "buyer_spend_share_us")
    assert slot["applies_to"].startswith("USD 62.8B (") and slot["max_percent"] == 10
    assert [s["key"] for s in retry.variables["slots"]] == ["buyer_spend_share_us"]
    assert "out of bounds" in retry.variables["feedback"][0]["reason"]
    assert "USD 62.8B" in render_prompt("propose_assumptions.v3", first.variables).user
    # Without its share, top_down is dropped; supply_side stays.
    keys = set(estimate.assumptions.values_list("key", flat=True))
    plan, notes = build_method_plan(out.update["selection"], keys, ["US"])
    assert [m["method"] for m in plan["methods"]] == ["supply_side"]
    assert any("assumption buyer_spend_share_us missing" in n for n in notes)


def _proposal(unit: str, low: str, base: str, high: str) -> Any:
    from apps.agent.llm.schemas import AssumptionProposal

    return AssumptionProposal(
        key="annual_spend_us", label="Spend per head", unit=unit,  # type: ignore[arg-type]
        currency="USD" if unit == "money" else None,
        low=Decimal(low), base=Decimal(base), high=Decimal(high),
        rationale="A guess with no supporting evidence.",
    )  # fmt: skip


def test_unanchored_assumption_gets_an_honest_wide_range() -> None:
    narrow = _proposal("money", "450", "520", "600")
    widened = propose_assumptions.widen_unanchored(narrow, None, anchored=False)
    assert widened.high / widened.low >= 2 and widened.low < narrow.low < widened.high
    assert widened.base == narrow.base and "no gathered fact supports it" in widened.rationale
    # Evidence-backed or already-wide ranges are left alone.
    assert propose_assumptions.widen_unanchored(narrow, None, anchored=True) == narrow
    wide = _proposal("money", "200", "520", "900")
    assert propose_assumptions.widen_unanchored(wide, None, anchored=False) == wide
    # Shares stay within 0-100 and the slot's own bound.
    share = _proposal("percent", "70", "75", "85")
    assert propose_assumptions.widen_unanchored(share, None, anchored=False).high == 100
    capped = propose_assumptions.widen_unanchored(
        _proposal("percent", "2", "3", "3.5"), {"max_percent": 4}, anchored=False
    )
    assert capped.high == 4


def test_consumer_bottom_up_asks_for_per_person_figures() -> None:
    """The buyer count is a population in persons: spend and share must be per person, so a
    per-household figure (pet food, groceries) is not multiplied by a head count."""
    from apps.agent.llm.schemas import MarketSpec

    spec = MarketSpec.model_validate(
        {**SPEC, "product": "Pet food", "buyer_type": "b2c", "buyer_description": "Households"}
    )
    population: Fact = FactFactory.create(
        source=DataSource.objects.get(slug="census_econ"),
        label="Population, total, United States, 2025",
        unit="persons", currency=None, value=Decimal(340_000_000), period_label="2025",
        period_start=date(2025, 1, 1), period_end=date(2025, 12, 31),
    )  # fmt: skip
    facts = _refs((population, "00"))
    selection = binding.select(spec, _plan("bottom_up"), facts, [])
    [draft] = selection.drafts
    assert draft["facts"] == {"buyers": [str(population.pk)]}
    for key in ("annual_spend_us", "adoption_share_us"):
        assert "PERSONS" in selection.slots[key]["purpose"]
        assert "average household size" in selection.slots[key]["purpose"]
