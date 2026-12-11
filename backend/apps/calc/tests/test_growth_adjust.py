"""growth_adjust.v1 and the plan's "adjust" entries: a published figure for another year is
brought to the target year in a traced node; the lineage recomputes it."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from apps.calc.engine import CalcError, run_formula
from apps.calc.formulas.registry import get_formula
from apps.calc.pipeline import run_calculation
from apps.calc.ranges import Range
from apps.calc.values import CalcValue
from apps.estimates.models import CalcInput, CalcNode, Estimate
from apps.ledger.models import AssumptionOrigin, Fact
from apps.ledger.services import create_assumption
from tests.factories import EstimateFactory, FactFactory

D = Decimal


def _value(kind: str, rng: Range, unit: str, currency: str | None = None) -> CalcValue:
    return CalcValue(kind="fact", ref=kind, label=kind, range=rng, unit=unit, currency=currency)  # type: ignore[arg-type]


def test_formula_discounts_a_future_figure_and_grows_a_past_one() -> None:
    fn = get_formula("growth_adjust.v1").fn
    back = fn(
        {"value": [Range.point(1000)], "growth_rate": [Range.point(10)], "years": [Range.point(-2)]}
    )
    assert back.base.quantize(D("0.0001")) == D("826.4463")  # 1000 / 1.1^2
    forward = fn(
        {"value": [Range.point(1000)], "growth_rate": [Range.point(10)], "years": [Range.point(3)]}
    )
    assert forward == Range.point(1331)


def test_formula_range_corners_stay_ordered() -> None:
    fn = get_formula("growth_adjust.v1").fn
    out = fn(
        {
            "value": [Range.of(90, 100, 110)],
            "growth_rate": [Range.of(4, 5, 6)],
            "years": [Range.of(-5, -4, -3)],
        }
    )
    assert out.low < out.base < out.high
    assert out.low > 0
    assert out.base.quantize(D("0.001")) == (D(100) / D("1.05") ** 4).quantize(D("0.001"))


@pytest.mark.parametrize("years", ["0.5", "61", "-61"])
def test_years_must_be_whole_and_bounded(years: str) -> None:
    with pytest.raises(CalcError):
        run_formula(
            "growth_adjust.v1",
            {
                "value": [_value("v", Range.point(100), "money", "USD")],
                "growth_rate": [_value("g", Range.point(5), "percent")],
                "years": [_value("y", Range.point(years), "count")],
            },
            key="k", label="l", currency="USD",
        )  # fmt: skip


def _plan(estimate: Estimate, figure: Fact, growth: Fact | None) -> None:
    create_assumption(
        estimate=estimate, key="scope_adjustment_us", label="scope", unit="percent",
        low=D(60), base=D(75), high=D(90), rationale="Scope of the published figure.",
    )  # fmt: skip
    plan: dict[str, Any] = {
        "methods": [
            {
                "method": "published", "formula_id": "published.v1", "geography": "US",
                "inputs": {
                    "published_value": [{"fact": str(figure.pk)}],
                    "scope_adjustment": [{"assumption": "scope_adjustment_us"}],
                },
            }
        ],
        "fx": [],
    }  # fmt: skip
    if growth is not None:
        create_assumption(
            estimate=estimate, key="year_offset_us", label="years", unit="count",
            low=D(-4), base=D(-4), high=D(-4), rationale="2026 - 2030.",
            origin=AssumptionOrigin.DEFAULT,
        )  # fmt: skip
        plan["adjust"] = [
            {
                "fact": str(figure.pk),
                "growth": {"fact": str(growth.pk)},
                "years": {"assumption": "year_offset_us"},
            }
        ]
    estimate.spec = {"method_plan": plan}
    estimate.save(update_fields=["spec"])


def _figure(**kw: Any) -> Fact:
    fact: Fact = FactFactory.create(
        value=D("586400000"), unit="money", currency="USD", tier="C",
        label="US veterinary software market", period_label="2030",
        period_start=date(2030, 1, 1), period_end=date(2030, 12, 31), **kw,
    )  # fmt: skip
    return fact


@pytest.mark.django_db
def test_published_2030_figure_is_discounted_to_2026_in_a_traced_node() -> None:
    estimate = EstimateFactory.create(currency="USD", target_year=2026)
    figure = _figure()
    growth: Fact = FactFactory.create(
        value=D("5.8"),
        unit="percent",
        tier="C",
        label="CAGR of US veterinary software market",
        period_label="2025-2030",
    )
    _plan(estimate, figure, growth)

    outcome = run_calculation(estimate)

    assert outcome.problems == []
    nodes = {n.key: n for n in CalcNode.objects.filter(estimate=estimate, revision=1)}
    adjusted = nodes[f"growth.fact.{figure.pk}"]
    assert adjusted.formula_id == "growth_adjust.v1" and adjusted.currency == "USD"
    expected = D("586400000") / D("1.058") ** 4
    assert abs(adjusted.value_base - expected) < D("0.01")
    roles = {i.role: i for i in CalcInput.objects.filter(node=adjusted)}
    assert roles["value"].fact_id == figure.pk
    assert roles["growth_rate"].fact_id == growth.pk
    years = roles["years"].assumption
    assert years is not None and years.key == "year_offset_us"
    tam = nodes["tam.published"]
    assert CalcInput.objects.get(node=tam, role="published_value").input_node_id == adjusted.pk
    # 586.4M raw x 75% would be 439.8M; the year-adjusted figure is far lower
    assert D("350000000") < outcome.results["TAM"].value_base < D("352000000")
    assert outcome.lineage is not None and outcome.lineage.ok
    assert str(growth.pk) in outcome.lineage.facts


@pytest.mark.django_db
def test_a_tier_d_growth_rate_makes_the_adjusted_figure_tier_d() -> None:
    from apps.calc.triangulate import InsufficientEvidence

    estimate = EstimateFactory.create(currency="USD", target_year=2026)
    figure = _figure()
    growth: Fact = FactFactory.create(
        value=D("5.8"), unit="percent", tier="D", label="CAGR of the market",
    )  # fmt: skip
    _plan(estimate, figure, growth)
    with pytest.raises(InsufficientEvidence):  # only method, tier D: never a central value
        run_calculation(estimate)


@pytest.mark.django_db
def test_figure_without_an_adjust_entry_is_used_as_is() -> None:
    estimate = EstimateFactory.create(currency="USD", target_year=2030)
    figure = _figure()
    _plan(estimate, figure, None)

    outcome = run_calculation(estimate)

    assert outcome.results["TAM"].value_base == D("439800000")
    assert not CalcNode.objects.filter(estimate=estimate, formula_id="growth_adjust.v1").exists()
