"""Check that every number of an estimate revision traces to facts and assumptions.

Walks results → method runs → output nodes → inputs, recursively, and recomputes each node
from its stored inputs with its registered formula. Used by tests and the Phase 1 gate script.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from apps.calc.formulas.registry import get_formula
from apps.calc.ranges import Range
from apps.calc.units import convert_currency
from apps.estimates.models import CalcInput, CalcNode, Estimate, MethodRun, MethodRunStatus
from apps.ledger.models import AssumptionHistory


@dataclass
class LineageReport:
    nodes_checked: int = 0
    facts: set[str] = field(default_factory=set)
    assumptions: set[str] = field(default_factory=set)
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def _input_range(inp: CalcInput) -> Range:
    if inp.fact is not None:
        return Range.point(inp.fact.value)
    if inp.assumption_id and inp.assumption_version is not None:
        h = AssumptionHistory.objects.get(
            assumption_id=inp.assumption_id, version=inp.assumption_version
        )
        return Range(h.value_low, h.value_base, h.value_high)
    node = inp.input_node
    if node is None:
        raise ValueError(f"calc input {inp.pk} has no fact, assumption or node")
    return Range(node.value_low, node.value_base, node.value_high)


def _check_node(node: CalcNode, report: LineageReport, seen: set[str]) -> None:
    if str(node.pk) in seen:
        return
    seen.add(str(node.pk))
    report.nodes_checked += 1
    inputs = list(node.inputs.select_related("fact", "input_node"))
    if not inputs:
        report.problems.append(f"node {node.key} has no inputs")
        return
    by_role: dict[str, list[Range]] = defaultdict(list)
    for inp in inputs:
        if inp.fact_id:
            report.facts.add(str(inp.fact_id))
        elif inp.assumption_id:
            report.assumptions.add(str(inp.assumption_id))
        elif inp.input_node_id:
            child = inp.input_node
            if child is None:
                report.problems.append(f"node {node.key} has an input without a source")
                continue
            if child.estimate_id != node.estimate_id or child.revision != node.revision:
                report.problems.append(f"node {node.key} uses a node from another revision")
            _check_node(child, report, seen)
        by_role[inp.role].append(_input_range(inp))
    stored = Range(node.value_low, node.value_base, node.value_high)
    if node.formula_id == "fx.convert.v1":
        recomputed = convert_currency(by_role["amount"][0], by_role["fx_rate"][0])
    else:
        recomputed = get_formula(node.formula_id).fn(by_role)
    if recomputed.quantized() != stored:
        report.problems.append(f"node {node.key} does not recompute to its stored value")


def verify_lineage(estimate: Estimate, revision: int) -> LineageReport:
    report = LineageReport()
    seen: set[str] = set()
    runs = MethodRun.objects.filter(estimate=estimate, revision=revision)
    for run in runs.select_related("output_node"):
        if run.status != MethodRunStatus.SUCCEEDED:
            continue
        if run.output_node is None:
            report.problems.append(f"method run {run.method} has no output node")
            continue
        if run.value_base != run.output_node.value_base:
            report.problems.append(f"method run {run.method} differs from its output node")
        _check_node(run.output_node, report, seen)
    for result in estimate.results.filter(revision=revision):
        contributing = runs.filter(measure=result.measure, status=MethodRunStatus.SUCCEEDED)
        if not contributing.exists():
            report.problems.append(f"result {result.measure} has no succeeded method run")
    return report
