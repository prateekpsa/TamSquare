"""The published method uses a figure for the TARGET year: another year is brought there with
the report's stated growth rate (traced), or the figure is not used as a central value."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from apps.agent.llm.schemas import MarketSpec
from apps.agent.nodes.binding import select
from apps.agent.nodes.calculate import build_method_plan, ensure_year_offsets
from apps.agent.state import FactRef, PlannedMethodState
from apps.calc.pipeline import run_calculation
from apps.estimates.models import CalcNode
from apps.ledger.models import Fact
from apps.sources.models import DataSource
from tests.factories import EstimateFactory, FactFactory

D = Decimal
pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("sources")]

SPEC = MarketSpec.model_validate(
    {"product": "Veterinary practice-management software", "buyer_type": "b2b",
     "geographies": ["US"], "target_year": 2026, "currency": "USD"}
)  # fmt: skip
PLAN = [PlannedMethodState(method="published", formula_id="published.v1", rationale="")]


def _size(
    year: int, value: str, *, tier: str = "C", series: str = "url:a", label: str = ""
) -> Fact:
    fact: Fact = FactFactory.create(
        source=DataSource.objects.get(slug="published_research"), series_id=series, tier=tier,
        label=label or "US veterinary software market", unit="money", currency="USD",
        value=D(value), period_label=str(year), period_start=date(year, 1, 1),
        period_end=date(year, 12, 31),
    )  # fmt: skip
    return fact


def _cagr(rate: str = "8", *, tier: str = "C", series: str = "url:a", label: str = "") -> Fact:
    fact: Fact = FactFactory.create(
        source=DataSource.objects.get(slug="published_research"), series_id=series, tier=tier,
        label=label or "CAGR of US veterinary software market", unit="percent", value=D(rate),
        period_label="2025-2030", period_start=date(2025, 1, 1), period_end=date(2030, 12, 31),
    )  # fmt: skip
    return fact


def _refs(*facts: Fact) -> list[FactRef]:
    return [
        FactRef(id=str(f.pk), geography="US", category="market_size",
                source=f.source.slug, code=None)
        for f in facts
    ]  # fmt: skip


def test_future_figure_with_the_reports_cagr_is_brought_to_the_target_year() -> None:
    figure, cagr = _size(2030, "586400000"), _cagr()

    selection = select(SPEC, PLAN, _refs(figure, cagr), [])

    [draft] = selection.drafts
    assert draft["facts"] == {"published_value": [str(figure.pk)]}
    assert draft["adjust"] == {
        "fact": str(figure.pk), "growth": str(cagr.pk), "years": -4,
        "years_key": "year_offset_us", "figure_year": 2030, "target_year": 2026,
    }  # fmt: skip
    assert "brought to 2026" in selection.slots["scope_adjustment_us"]["purpose"]


def test_future_figure_without_a_growth_rate_is_never_used_raw() -> None:
    figure = _size(2030, "586400000")

    selection = select(SPEC, PLAN, _refs(figure), [])

    assert selection.drafts == []
    [note] = selection.notes
    assert "published skipped" in note and "2030" in note and "growth rate" in note
    assert "scope_adjustment_us" not in selection.slots


def test_growth_rate_of_another_report_is_not_used() -> None:
    selection = select(SPEC, PLAN, _refs(_size(2030, "586400000"), _cagr(series="url:b")), [])
    assert selection.drafts == []


def test_growth_rate_of_another_segment_is_not_used_when_the_report_has_several() -> None:
    figure = _size(2030, "586400000")
    other = _cagr(label="CAGR of the equine hospital segment")
    third = _cagr("12", label="CAGR of the pet insurance segment")
    assert select(SPEC, PLAN, _refs(figure, other, third), []).drafts == []


def test_figure_for_the_target_year_is_used_as_is() -> None:
    figure = _size(2026, "500000000")

    [draft] = select(SPEC, PLAN, _refs(figure), []).drafts

    assert "adjust" not in draft and draft["facts"] == {"published_value": [str(figure.pk)]}


def test_figure_one_year_off_without_growth_is_used_as_is_and_flagged() -> None:
    selection = select(SPEC, PLAN, _refs(_size(2025, "500000000")), [])

    [draft] = selection.drafts
    assert "adjust" not in draft
    assert "year mismatch" in selection.slots["scope_adjustment_us"]["purpose"]


def test_base_year_figure_beats_the_forecast_year() -> None:
    forecast, base, cagr = _size(2030, "586400000"), _size(2024, "420000000"), _cagr()

    [draft] = select(SPEC, PLAN, _refs(forecast, base, cagr), []).drafts

    assert draft["facts"] == {"published_value": [str(base.pk)]}
    assert draft["adjust"]["years"] == 2  # 2024 → 2026, grown at the report's rate


def test_a_growth_rate_of_tier_d_lowers_the_figures_tier_in_the_ranking() -> None:
    weak = _size(2030, "586400000", series="url:weak")
    weak_cagr = _cagr(tier="D", series="url:weak")
    solid = _size(2026, "300000000", series="url:solid", tier="C")

    [draft] = select(SPEC, PLAN, _refs(weak, weak_cagr, solid), []).drafts

    assert draft["facts"] == {"published_value": [str(solid.pk)]}


def test_end_to_end_adjustment_is_traced_and_the_assumption_is_visible() -> None:
    estimate: Any = EstimateFactory.create(currency="USD", target_year=2026)
    figure, cagr = _size(2030, "586400000"), _cagr("5.8")
    selection = select(SPEC, PLAN, _refs(figure, cagr), [])
    ensure_year_offsets(estimate, selection.drafts)
    from apps.ledger.services import create_assumption

    create_assumption(
        estimate=estimate, key="scope_adjustment_us", label="scope", unit="percent",
        low=D(60), base=D(75), high=D(90), rationale="Scope of the published figure.",
    )  # fmt: skip
    plan, _notes = build_method_plan(
        selection.drafts, set(estimate.assumptions.values_list("key", flat=True)), ["US"]
    )
    assert plan["adjust"] == [
        {"fact": str(figure.pk), "growth": {"fact": str(cagr.pk)},
         "years": {"assumption": "year_offset_us"}}
    ]  # fmt: skip
    offset = estimate.assumptions.get(key="year_offset_us")
    assert (offset.value_base, offset.unit, offset.origin) == (D(-4), "count", "default")
    estimate.spec = {"method_plan": plan}
    estimate.save(update_fields=["spec"])

    outcome = run_calculation(estimate)

    assert outcome.problems == []
    assert outcome.lineage is not None and outcome.lineage.ok
    assert CalcNode.objects.filter(estimate=estimate, formula_id="growth_adjust.v1").count() == 1
    # 586.4M / 1.058^4 x 75%, not 586.4M x 75% = 439.8M
    assert D("350000000") < outcome.results["TAM"].value_base < D("352000000")
