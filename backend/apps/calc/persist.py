"""Write calculator output to the lineage tables (CalcNode, CalcInput, MethodRun, results).

Nodes are written in the order they were computed (topological), inside one transaction, so
an input node always exists before the node that uses it and cycles are impossible.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction

from apps.calc.engine import CalcError, NodeResult
from apps.calc.grading import GradeResult
from apps.calc.ranges import Range
from apps.calc.triangulate import Triangulation
from apps.calc.values import CalcValue
from apps.estimates.models import (
    CalcInput,
    CalcNode,
    Estimate,
    EstimateResult,
    MethodRun,
    MethodRunStatus,
)
from apps.ledger.models import Assumption, Fact, FactStatus


def fact_value(fact: Fact) -> CalcValue:
    if fact.status != FactStatus.ACTIVE:
        raise CalcError(f"fact {fact.pk} is {fact.status}; use the fact that supersedes it")
    return CalcValue(
        kind="fact",
        ref=str(fact.pk),
        label=fact.label,
        range=Range.point(fact.value),
        unit=fact.unit,
        currency=fact.currency,
        tier=fact.tier,
        period_end=fact.period_end,
    )


def assumption_value(assumption: Assumption) -> CalcValue:
    return CalcValue(
        kind="assumption",
        ref=str(assumption.pk),
        label=assumption.label,
        range=Range(assumption.value_low, assumption.value_base, assumption.value_high),
        unit=assumption.unit,
        currency=assumption.currency,
        version=assumption.version,
    )


class LineageWriter:
    """Writes nodes for one estimate revision; remembers node keys → rows."""

    def __init__(self, estimate: Estimate, revision: int) -> None:
        self.estimate = estimate
        self.revision = revision
        self.nodes: dict[str, CalcNode] = {}

    def save_node(self, node: NodeResult) -> CalcNode:
        if node.key in self.nodes:
            raise CalcError(f"node {node.key!r} already written in this revision")
        row = CalcNode.objects.create(
            estimate=self.estimate,
            revision=self.revision,
            key=node.key,
            label=node.label[:300],
            formula_id=node.formula_id,
            expression=node.expression[:500],
            unit=node.unit,
            currency=node.currency,
            value_low=node.range.low,
            value_base=node.range.base,
            value_high=node.range.high,
        )
        for role, value in node.inputs:
            CalcInput.objects.create(node=row, role=role, **self._source_of(value))
        self.nodes[node.key] = row
        return row

    def _source_of(self, value: CalcValue) -> dict[str, Any]:
        if value.kind == "fact":
            if not Fact.objects.filter(pk=value.ref, status=FactStatus.ACTIVE).exists():
                raise CalcError(f"fact {value.ref} does not exist or is not active")
            return {"fact_id": value.ref}
        if value.kind == "assumption":
            assumption = Assumption.objects.filter(pk=value.ref, estimate=self.estimate).first()
            if assumption is None:
                raise CalcError(f"assumption {value.ref} does not belong to this estimate")
            return {"assumption_id": value.ref, "assumption_version": value.version}
        if value.kind == "node":
            if value.ref not in self.nodes:
                raise CalcError(f"node {value.ref!r} must be written before it is used")
            return {"input_node": self.nodes[value.ref]}
        raise CalcError(f"unknown input kind {value.kind!r}")

    def save_method_run(
        self,
        *,
        measure: str,
        method: str,
        route: str | None,
        formula_id: str,
        node: NodeResult | None,
        weight: Any = None,
        grade: str | None = None,
        notes: str = "",
    ) -> MethodRun:
        output = self.nodes.get(node.key) if node else None
        if node is not None and output is None:
            output = self.save_node(node)
        return MethodRun.objects.create(
            estimate=self.estimate,
            revision=self.revision,
            measure=measure,
            method=method,
            route=route,
            formula_id=formula_id,
            status=MethodRunStatus.SUCCEEDED if node else MethodRunStatus.INSUFFICIENT_DATA,
            value_low=node.range.low if node else None,
            value_base=node.range.base if node else None,
            value_high=node.range.high if node else None,
            weight=weight,
            grade=grade,
            output_node=output,
            notes=notes,
        )

    def save_result(
        self,
        *,
        measure: str,
        triangulation: Triangulation,
        grade: GradeResult,
        currency: str,
        horizon_years: int | None = None,
    ) -> EstimateResult:
        r = triangulation.range
        return EstimateResult.objects.create(
            estimate=self.estimate,
            revision=self.revision,
            measure=measure,
            value_low=r.low,
            value_base=r.base,
            value_high=r.high,
            currency=currency,
            grade=grade.grade,
            horizon_years=horizon_years,
            divergence_flag=triangulation.divergence_flag,
            divergence_driver=triangulation.divergence_driver,
        )


@transaction.atomic
def new_revision(estimate: Estimate) -> int:
    locked = Estimate.objects.select_for_update().get(pk=estimate.pk)
    locked.current_revision += 1
    locked.save(update_fields=["current_revision", "updated_at"])
    estimate.current_revision = locked.current_revision
    return locked.current_revision
