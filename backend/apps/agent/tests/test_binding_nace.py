"""Facts of the several NACE Rev. 2 codes a NACE Rev. 2.1 mapping was translated to are all used."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from apps.agent.llm.schemas import MarketSpec
from apps.agent.nodes.binding import select
from apps.agent.state import FactRef, MappingState, PlannedMethodState
from apps.ledger.models import Fact
from apps.sources.models import DataSource
from apps.taxonomy.models import IndustryCode
from apps.taxonomy.tests.links import link
from tests.factories import FactFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("sources")]

SPEC = MarketSpec.model_validate(
    {"product": "Bicycles and e-bikes", "buyer_type": "b2c", "geographies": ["DE"],
     "target_year": 2026, "currency": "EUR"}
)  # fmt: skip


def _turnover(
    code: str, value: str, *, year: int = 2022, measure: str = "NETTUR_MEUR", unit: str = "money"
) -> Fact:
    link("nace_r2_1", "47.63", "nace_r2", {code: "partial"})
    fact: Fact = FactFactory.create(
        source=DataSource.objects.get(slug="eurostat"), unit=unit, currency="EUR",
        label=f"Eurostat SBS: Net turnover, NACE Rev. 2 {code}, Germany, {year}; matches "
        "NACE Rev. 2.1 47.63 (partial correspondence)",
        value=Decimal(value), geography="DE", dataset=None,
        series_id=f"sbs_ovw_act:{measure}:DE:G{code.replace('.', '')}",
        industry_code=IndustryCode.objects.get(system__slug="nace_r2", code=code),
        period_label=str(year), period_start=date(year, 1, 1), period_end=date(year, 12, 31),
    )  # fmt: skip
    return fact


def test_every_linked_rev2_code_is_summed_not_one_picked() -> None:
    sporting = _turnover("47.64", "5000000000")
    online = _turnover("47.91", "9000000000")
    other_year = _turnover("47.99", "300000000", year=2021)  # not the same year: not summed
    # A count of enterprises, not money: it must never tie with the turnover series.
    other_measure = _turnover("47.64", "80", measure="ENT_NR", unit="count")
    refs = [
        FactRef(id=str(f.pk), geography="DE", category="official", source="eurostat", code="47.63")
        for f in (sporting, online, other_year, other_measure)
    ]
    mappings = [
        MappingState(id="m1", geography="DE", system="nace_r2_1", code="47.63",
                     title="Retail sale of sporting equipment", confidence="0.9", is_niche=True)
    ]  # fmt: skip
    plan = [PlannedMethodState(method="supply_side", formula_id="supply_side.v1", rationale="")]

    selection = select(SPEC, plan, refs, mappings)

    [draft] = selection.drafts
    ids = set(draft["facts"]["supplier_revenue"])
    assert ids == {str(sporting.pk), str(online.pk)}
    slot = selection.slots["seller_product_share_de"]
    assert "47.64" in slot["applies_to"] and "47.91" in slot["applies_to"]
    assert "partial correspondence" in slot["purpose"]


def test_the_same_observation_requested_by_two_mapped_codes_is_counted_once() -> None:
    first = _turnover("45.40", "5369710000")
    again = _turnover("45.40", "5369710000")
    again.label = first.label.replace("47.63", "30.92")  # same datum, asked for by 30.92
    again.pk = None
    again.natural_key_sha256 = "b" * 64
    again.save()
    refs = [
        FactRef(id=str(f.pk), geography="DE", category="official", source="eurostat", code=c)
        for f, c in ((first, "47.63"), (again, "30.92"))
    ]
    mappings = [
        MappingState(id=f"m{c}", geography="DE", system="nace_r2_1", code=c, title=c,
                     confidence="0.9", is_niche=True)
        for c in ("47.63", "30.92")
    ]  # fmt: skip
    plan = [PlannedMethodState(method="supply_side", formula_id="supply_side.v1", rationale="")]

    [draft] = select(SPEC, plan, refs, mappings).drafts

    assert len(draft["facts"]["supplier_revenue"]) == 1
