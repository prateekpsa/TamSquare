"""Run a registered formula on traced inputs and return a calc node (pure; no database).

A node is accepted only if every input is a fact, an assumption or an earlier node, the input
units match the formula, and money is already in the estimate's currency (architecture.md §2,
rule 3). The persistence layer (calc/persist.py) writes the node and its inputs.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

from apps.calc.formulas.registry import Formula, get_formula
from apps.calc.ranges import Range
from apps.calc.units import convert_currency, require_currency, require_unit
from apps.calc.values import CalcValue

TIER_ORDER = {"A": 0, "B": 1, "C": 2, "D": 3}


class CalcError(ValueError):
    pass


@dataclass(frozen=True)
class NodeResult:
    key: str
    label: str
    formula_id: str
    expression: str
    unit: str
    currency: str | None
    range: Range
    inputs: tuple[tuple[str, CalcValue], ...]  # (role, value) in a stable order
    worst_tier: str | None = None
    oldest_period_end: date | None = None
    notes: dict[str, str] = field(default_factory=dict)

    def as_value(self) -> CalcValue:
        """Use this node as an input to a later node."""
        return CalcValue(
            kind="node",
            ref=self.key,
            label=self.label,
            range=self.range,
            unit=self.unit,
            currency=self.currency,
            worst_tier=self.worst_tier,
            oldest_period_end=self.oldest_period_end,
        )

    def facts(self) -> list[CalcValue]:
        return [v for _, v in self.inputs if v.kind == "fact"]


def _worst_tier(values: list[CalcValue]) -> str | None:
    tiers = [t for t in (v.effective_tier for v in values) if t]
    return max(tiers, key=TIER_ORDER.__getitem__) if tiers else None


def _oldest(values: list[CalcValue]) -> date | None:
    dates = [d for d in (v.effective_period_end for v in values) if d]
    return min(dates) if dates else None


def run_formula(
    formula_id: str,
    inputs: Mapping[str, list[CalcValue]],
    *,
    key: str,
    label: str,
    currency: str,
) -> NodeResult:
    formula: Formula = get_formula(formula_id)
    unknown = set(inputs) - {s.role for s in formula.inputs}
    if unknown:
        raise CalcError(f"{formula_id}: unknown input roles {sorted(unknown)}")
    ranges: dict[str, list[Range]] = {}
    ordered: list[tuple[str, CalcValue]] = []
    for spec in formula.inputs:
        values = list(inputs.get(spec.role) or [])
        if spec.required and not values:
            raise CalcError(f"{formula_id}: missing required input {spec.role!r}")
        if len(values) > 1 and not spec.multiple:
            raise CalcError(f"{formula_id}: input {spec.role!r} takes one value")
        for v in values:
            if v.kind not in ("fact", "assumption", "node"):
                raise CalcError(f"{formula_id}: input {spec.role!r} is not a traced value")
            require_unit(v, spec.units, spec.role)
            require_currency(v, currency, spec.role)
            ordered.append((spec.role, v))
        if values:
            ranges[spec.role] = [v.range for v in values]
    try:
        result = formula.fn(ranges)
    except (ArithmeticError, ValueError) as exc:
        raise CalcError(f"{formula_id}: {exc}") from exc
    used = [v for _, v in ordered]
    return NodeResult(
        key=key,
        label=label,
        formula_id=formula.id,
        expression=formula.expression,
        unit=formula.output_unit,
        currency=currency if formula.output_unit == "money" else None,
        range=result.quantized(),
        inputs=tuple(ordered),
        worst_tier=_worst_tier(used),
        oldest_period_end=_oldest(used),
    )


def convert_node(
    amount: CalcValue, rate: CalcValue, *, to_currency: str, key: str, label: str
) -> NodeResult:
    """Currency conversion as a traced node: amount (FROM) × rate (TO per FROM)."""
    if amount.unit != "money" or not amount.currency:
        raise CalcError("only money values can be converted")
    if rate.unit != "ratio":
        raise CalcError("exchange rate must have unit 'ratio' (TO per 1 FROM)")
    converted = convert_currency(amount.range, rate.range)
    return NodeResult(
        key=key,
        label=label,
        formula_id="fx.convert.v1",
        expression=f"amount ({amount.currency}) × rate ({to_currency} per {amount.currency})",
        unit="money",
        currency=to_currency,
        range=converted.quantized(),
        inputs=(("amount", amount), ("fx_rate", rate)),
        worst_tier=_worst_tier([amount, rate]),
        oldest_period_end=_oldest([amount, rate]),
    )
