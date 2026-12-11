"""Currency conversion with official (currency per USD) rates: fx.invert.v1 + fx.convert.v1."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from apps.calc.engine import CalcError, convert_node, run_formula
from apps.calc.formulas.registry import get_formula
from apps.calc.pipeline import run_calculation
from apps.calc.ranges import Range
from apps.calc.values import CalcValue
from apps.estimates.models import CalcInput, CalcNode, Estimate
from apps.ledger.models import Fact
from apps.ledger.services import create_assumption
from tests.factories import EstimateFactory, FactFactory

D = Decimal
pytestmark = pytest.mark.django_db


def _fact(value: str, unit: str, **kw: Any) -> Fact:
    fact: Fact = FactFactory.create(value=D(value), unit=unit, **kw)
    return fact


def _top_down(estimate: Estimate, parent: Fact, fx: list[dict[str, Any]]) -> None:
    create_assumption(
        estimate=estimate, key="share", label="share", unit="percent",
        low=D("0.2"), base=D("0.3"), high=D("0.5"), rationale="Test range.",
    )  # fmt: skip
    estimate.spec = {
        "method_plan": {
            "methods": [
                {
                    "method": "top_down",
                    "formula_id": "top_down.v1",
                    "geography": parent.geography,
                    "inputs": {
                        "parent_market": [{"fact": str(parent.pk)}],
                        "niche_share": [{"assumption": "share"}],
                    },
                }
            ],
            "fx": fx,
        }
    }
    estimate.save(update_fields=["spec"])


def test_inr_fact_converts_to_usd_with_inverted_official_rate() -> None:
    estimate = EstimateFactory.create(currency="USD")
    receipts = _fact("200000000000", "money", currency="INR", geography="IN")
    inr_per_usd = _fact("80", "ratio", label="INR per USD, period average, 2023", geography="IN")
    rate = {"fact": str(inr_per_usd.pk)}
    _top_down(estimate, receipts, [{"from": "INR", "to": "USD", "rate": rate, "invert": True}])

    outcome = run_calculation(estimate)

    assert outcome.problems == []
    nodes = {n.key: n for n in CalcNode.objects.filter(estimate=estimate, revision=1)}
    inverse = nodes["fx.rate.INR.USD"]
    assert inverse.formula_id == "fx.invert.v1" and inverse.unit == "ratio"
    assert inverse.value_base == D("0.0125") and inverse.currency is None
    assert CalcInput.objects.get(node=inverse).fact_id == inr_per_usd.pk
    converted = nodes[f"fx.fact.{receipts.pk}"]
    assert converted.formula_id == "fx.convert.v1" and converted.currency == "USD"
    assert converted.value_base == D("2500000000")  # 200B INR / 80
    assert CalcInput.objects.get(node=converted, role="fx_rate").input_node_id == inverse.pk
    assert outcome.results["TAM"].value_base == D("7500000")  # 2.5B × 0.3%
    assert outcome.lineage is not None and outcome.lineage.ok
    assert str(inr_per_usd.pk) in outcome.lineage.facts
    assert outcome.lineage.nodes_checked == 3  # invert, convert, top-down (one geography)


def test_cross_rate_goes_through_usd_in_two_traced_steps() -> None:
    estimate = EstimateFactory.create(currency="EUR")
    receipts = _fact("1000000000", "money", currency="GBP", geography="GB")
    gbp = _fact("0.8", "ratio", label="GBP per USD", geography="GB")
    eur = _fact("0.9", "ratio", label="EUR per USD", geography="DE")
    _top_down(
        estimate,
        receipts,
        [
            {"from": "GBP", "to": "USD", "rate": {"fact": str(gbp.pk)}, "invert": True},
            {"from": "USD", "to": "EUR", "rate": {"fact": str(eur.pk)}},
        ],
    )

    outcome = run_calculation(estimate)

    assert outcome.problems == []
    nodes = {n.key: n for n in CalcNode.objects.filter(estimate=estimate, revision=1)}
    assert nodes[f"fx.USD.fact.{receipts.pk}"].value_base == D("1250000000")
    assert nodes[f"fx.fact.{receipts.pk}"].value_base == D("1125000000")  # × 0.9 EUR/USD
    assert outcome.lineage is not None and outcome.lineage.ok


def test_invert_rejects_non_positive_rate() -> None:
    zero = CalcValue(kind="fact", ref="x", label="bad", range=Range.point(0), unit="ratio")
    with pytest.raises(CalcError):
        run_formula("fx.invert.v1", {"rate": [zero]}, key="k", label="l", currency="USD")


def test_convert_is_a_registered_formula_used_by_convert_node() -> None:
    formula = get_formula("fx.convert.v1")
    assert [s.role for s in formula.inputs] == ["amount", "fx_rate"]
    assert formula.fn({"amount": [Range.point(1000)], "fx_rate": [Range.point("0.012")]}) == (
        Range.point(12)
    )
    amount = CalcValue(
        kind="fact", ref="a", label="receipts", range=Range.point(1000), unit="money",
        currency="INR",
    )  # fmt: skip
    rate = CalcValue(kind="fact", ref="r", label="USD per INR", range=Range.point(1), unit="ratio")
    node = convert_node(amount, rate, to_currency="USD", key="fx", label="l")
    assert node.formula_id == "fx.convert.v1" and node.unit == "money" and node.currency == "USD"


def test_convert_node_checks_units_currency_and_rate() -> None:
    def value(unit: str, currency: str | None = None, base: int = 1) -> CalcValue:
        return CalcValue(
            kind="fact", ref=unit, label=unit, range=Range.point(base), unit=unit,
            currency=currency,
        )  # fmt: skip

    amount, rate = value("money", "INR"), value("ratio")
    with pytest.raises(CalcError, match="'amount'"):
        convert_node(value("count"), rate, to_currency="USD", key="k", label="l")
    with pytest.raises(CalcError, match="'fx_rate'"):
        convert_node(amount, value("percent"), to_currency="USD", key="k", label="l")
    with pytest.raises(CalcError, match="no currency"):
        convert_node(value("money"), rate, to_currency="USD", key="k", label="l")
    with pytest.raises(CalcError, match="positive"):
        convert_node(amount, value("ratio", base=0), to_currency="USD", key="k", label="l")
