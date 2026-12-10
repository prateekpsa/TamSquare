"""Binding uses foreign-currency money facts when an official exchange rate was fetched."""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.agent.llm.schemas import MarketSpec
from apps.agent.nodes.binding import select
from apps.agent.nodes.calculate import build_method_plan
from apps.agent.nodes.fetch_official import fx_targets
from apps.agent.state import FactRef, MappingState, PlannedMethodState
from apps.ledger.models import Fact
from apps.sources.models import DataSource
from tests.factories import FactFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("sources")]


def test_india_market_in_usd_binds_inr_fact_with_inverted_rate() -> None:
    spec = MarketSpec.model_validate(
        {"product": "Veterinary software", "buyer_type": "b2b", "geographies": ["IN"],
         "target_year": 2026, "currency": "USD"}
    )  # fmt: skip
    assert fx_targets(spec) == {"INR": "IN"}
    revenue: Fact = FactFactory.create(
        source=DataSource.objects.get(slug="mospi"), label="Total output, NIC 7500, 2023",
        unit="money", currency="INR", value=Decimal("90000000000"), geography="IN",
    )  # fmt: skip
    rate: Fact = FactFactory.create(
        source=DataSource.objects.get(slug="world_bank"), series_id="PA.NUS.FCRF",
        label="Official exchange rate, India: INR per USD, period average, 2023",
        unit="ratio", value=Decimal("82.6"), geography="IN",
    )  # fmt: skip
    facts = [
        FactRef(id=str(revenue.pk), geography="IN", category="official", source="mospi",
                code="7500"),
        FactRef(id=str(rate.pk), geography="IN", category="official", source="world_bank",
                code=None),
    ]  # fmt: skip
    mappings = [
        MappingState(id="m1", geography="IN", system="nic_2008", code="7500",
                     title="Veterinary activities", confidence="0.9", is_niche=False)
    ]  # fmt: skip
    plan = [PlannedMethodState(method="top_down", formula_id="top_down.v1", rationale="")]

    selection = select(spec, plan, facts, mappings)

    [draft] = selection.drafts
    assert draft["facts"] == {"parent_market": [str(revenue.pk)]}
    fx = [{"from": "INR", "to": "USD", "rate": {"fact": str(rate.pk)}, "invert": True}]
    assert draft["fx"] == fx
    method_plan, _ = build_method_plan(selection.drafts, {"buyer_spend_share_in"}, ["IN"])
    assert method_plan["fx"] == fx
