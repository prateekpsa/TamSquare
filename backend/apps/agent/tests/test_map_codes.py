"""Code mapping keeps the buyer industry and the seller industry apart (fake LLM, keyword
taxonomy search): buyers are searched by who they are, sellers by what is sold, and the model
cannot offer a seller-industry code as the buyer industry."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from apps.accounts.models import User
from apps.agent.llm.schemas import MarketSpec
from apps.agent.nodes import binding, map_codes
from apps.agent.state import MappingState
from apps.estimates.models import Estimate
from apps.taxonomy.models import ClassificationSystem, IndustryCode
from apps.taxonomy.services import CodeMatch
from tests.factories import EstimateFactory

pytestmark = pytest.mark.django_db

SYSTEM = "nic_2008"
SPEC: dict[str, Any] = {
    "product": "reservation software",
    "buyer_type": "b2b",
    "buyer_description": "independent hotels",
    "geographies": ["IN"],
    "target_year": 2026,
    "currency": "INR",
    "search_terms": [
        "buyer: hotels and similar accommodation",
        "seller: software publishing",
        "seller: wholesale of software",
    ],
}
CODES = {
    "5820": "Software publishing",
    "4651": "Wholesale of computers and software",
    "5510": "Hotels and similar accommodation",
    "5520": "Camping grounds",
}


@pytest.fixture
def codes() -> dict[str, IndustryCode]:
    system, _ = ClassificationSystem.objects.get_or_create(
        slug=SYSTEM,
        defaults={"name": "NIC 2008", "version": "2008", "source_url": "https://example.org"},
    )
    return {
        code: IndustryCode.objects.create(system=system, code=code, title=title, level=4)
        for code, title in CODES.items()
    }


def _estimate(analyst: User) -> Estimate:
    estimate: Estimate = EstimateFactory.create(created_by=analyst, question="Hotel software?")
    return estimate


def _choice(
    code: str, role: str, *, principal: bool = False, niche: bool = False
) -> dict[str, Any]:
    return {
        "system": SYSTEM,
        "code": code,
        "role": role,
        "confidence": "0.8",
        "is_niche": niche,
        "principal_output": principal,
    }


def test_phrases_are_split_by_role() -> None:
    spec = MarketSpec.model_validate({**SPEC, "search_terms": [*SPEC["search_terms"], "hotels"]})
    buyer, seller = map_codes.role_phrases(spec)
    assert buyer == ["hotels and similar accommodation", "hotels", "independent hotels"]
    assert seller == ["software publishing", "wholesale of software", "hotels", spec.product]
    # Consumers are not an industry: no buyer search at all.
    consumer = MarketSpec.model_validate({**SPEC, "buyer_type": "b2c"})
    assert map_codes.role_phrases(consumer)[0] == []


def test_candidates_are_searched_per_role(codes: dict[str, IndustryCode]) -> None:
    found = map_codes.candidates(MarketSpec.model_validate(SPEC), SYSTEM)
    buyer = {m.code.code for m in found.buyer}
    seller = {m.code.code for m in found.seller}
    assert "5510" in buyer and "5820" not in buyer
    assert {"5820", "4651"} <= seller and "5510" not in seller


def test_precise_phrase_is_not_crowded_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """A phrase with many strong generic matches must not push out the one code another
    phrase found (the electrical-installation code lost to a pile of construction codes)."""
    system = ClassificationSystem.objects.create(
        slug="x", name="X", version="1", source_url="https://example.org"
    )

    def match(code: str, score: str) -> CodeMatch:
        row = IndustryCode.objects.create(system=system, code=code, title=code, level=2)
        return CodeMatch(row, Decimal(score), "vector")

    generic = [match(f"41{i}", "0.7") for i in range(15)]
    precise = [match("4321", "0.58"), match("4322", "0.57")]
    results = {"generic": generic, "precise": precise}
    monkeypatch.setattr(
        map_codes, "search_codes", lambda phrase, system, limit: results[phrase][:limit]
    )
    chosen = map_codes._search(["generic", "precise"], "x", 12)
    codes_found = [m.code.code for m in chosen]
    assert len(codes_found) == 12 and "4321" in codes_found and "4322" in codes_found


def test_seller_code_cannot_be_the_buyer_industry(
    codes: dict[str, IndustryCode], fake_llm: Any, analyst: User
) -> None:
    spec = MarketSpec.model_validate(SPEC)
    found = map_codes.candidates(spec, SYSTEM)
    fake_llm.add(
        "map_codes.v3",
        {
            "geography": "IN",
            "choices": [
                _choice("5820", "buyer"),  # the seller industry offered as buyers
                _choice("5510", "buyer"),
                _choice("5820", "seller", principal=True, niche=False),
                _choice("5510", "seller"),  # a buyer-list code is not a seller candidate
            ],
        },
    )
    accepted, rejected, _ = map_codes._rank(_estimate(analyst), spec, "IN", SYSTEM, found)
    assert [(c.code, c.role, c.is_niche) for c in accepted] == [
        ("5510", "buyer", False),
        ("5820", "seller", True),
    ]
    assert accepted[1].principal_output
    assert {"code": "5820", "role": "buyer", "system": SYSTEM} in rejected
    assert {"code": "5510", "role": "seller", "system": SYSTEM} in rejected
    # Both lists were shown to the model, labelled.
    [call] = [c for c in fake_llm.calls if c.prompt_id == "map_codes.v3"]
    buyer_codes = [c["code"] for c in call.variables["buyer_candidates"]]
    assert "5510" in buyer_codes and "5820" not in buyer_codes
    assert "5820" in [c["code"] for c in call.variables["seller_candidates"]]


def test_consumer_market_takes_sellers_only(
    codes: dict[str, IndustryCode], fake_llm: Any, analyst: User
) -> None:
    spec = MarketSpec.model_validate({**SPEC, "buyer_type": "b2c"})
    found = map_codes.candidates(spec, SYSTEM)
    assert found.buyer == []
    fake_llm.add(
        "map_codes.v3",
        {
            "geography": "IN",
            "choices": [_choice("5510", "buyer"), _choice("5820", "seller", niche=True)],
        },
    )
    accepted, rejected, _ = map_codes._rank(_estimate(analyst), spec, "IN", SYSTEM, found)
    assert [(c.code, c.role, c.is_niche) for c in accepted] == [("5820", "seller", True)]
    assert rejected[0]["code"] == "5510"


def _mapping(code: str, title: str, niche: bool) -> MappingState:
    return MappingState(
        id=code, geography="IN", system=SYSTEM, code=code, title=title, confidence="0.9",
        is_niche=niche,
    )  # fmt: skip


def test_buyer_code_nested_with_a_seller_code_is_not_a_buyer_pool() -> None:
    """Whatever the flag says, the sellers' own industry never supplies the buyer count."""
    spec = MarketSpec.model_validate(SPEC)
    mappings = [_mapping("5820", "Software publishing", False), _mapping("58", "Publishing", True)]
    builder = binding._Builder(spec, binding._Pool([]), mappings)
    assert builder._buyer_mappings("IN") == []
    mappings = [_mapping("5510", "Hotels", False), _mapping("5820", "Software publishing", True)]
    builder = binding._Builder(spec, binding._Pool([]), mappings)
    assert [m["code"] for m in builder._buyer_mappings("IN")] == ["5510"]


@pytest.mark.usefixtures("sources")
def test_principal_seller_industry_share_is_large_not_a_slice() -> None:
    """The product is most of its own industry's revenue: the vertical share is bounded below
    (a 1% share of tractor manufacturing for tractors), with a wider cap."""
    from datetime import date

    from apps.ledger.models import Fact
    from apps.sources.models import DataSource
    from tests.factories import FactFactory

    spec = MarketSpec.model_validate(SPEC)
    source = DataSource.objects.get(slug="mospi")
    fact: Fact = FactFactory.create(
        source=source, label="Total output, NIC 5820 Software publishing, 2022",
        unit="money", currency="INR", value=Decimal(10**12), period_label="2022",
        period_start=date(2022, 1, 1), period_end=date(2022, 12, 31),
    )  # fmt: skip
    from apps.agent.state import FactRef, PlannedMethodState

    refs = [
        FactRef(id=str(fact.pk), geography="IN", category="official", source="mospi", code="5820")
    ]
    plan = [PlannedMethodState(method="supply_side", formula_id="supply_side.v1", rationale="")]
    mappings = [_mapping("5820", "Software publishing", True)]
    plain = binding.select(spec, plan, refs, mappings)
    slot = plain.slots["vertical_share_in"]
    assert slot["max_percent"] == binding.MAX_VERTICAL_SHARE and "min_percent" not in slot
    main = binding.select(spec, plan, refs, mappings, principal=["IN:5820"])
    slot = main.slots["vertical_share_in"]
    assert slot["max_percent"] == 100 and slot["min_percent"] == binding.MIN_PRINCIPAL_SHARE
    assert "main output" in slot["purpose"]


def test_no_buyer_code_when_buyers_are_not_defined_by_an_industry(
    codes: dict[str, IndustryCode], fake_llm: Any, analyst: User
) -> None:
    """Buyers defined by size ("small businesses") have no industry: the model's buyer pick (an
    industry only related to the product's subject) is dropped; the seller pick stays."""
    spec = MarketSpec.model_validate(SPEC)
    found = map_codes.candidates(spec, SYSTEM)
    fake_llm.add(
        "map_codes.v3",
        {
            "geography": "IN",
            "buyers_defined_by_industry": False,
            "choices": [_choice("5510", "buyer"), _choice("5820", "seller")],
        },
    )
    accepted, rejected, _ = map_codes._rank(_estimate(analyst), spec, "IN", SYSTEM, found)
    assert [(c.code, c.role) for c in accepted] == [("5820", "seller")]
    assert rejected[0]["reason"] == "buyers are not defined by an industry"
