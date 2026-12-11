"""Shared data for the export builders: one revision of one estimate, read once."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from apps.estimates.models import (
    CalcInput,
    CalcNode,
    Estimate,
    EstimateResult,
    MethodRun,
    SamSegment,
    SomSetting,
)
from apps.estimates.serializers import public_spec
from apps.ledger.models import Assumption, AssumptionHistory, Fact
from apps.sources.connectors.base import Citation
from apps.sources.connectors.citations import cite_fact
from core.decimal_utils import to_api

_MEASURE_ORDER = {"TAM": 0, "SAM": 1, "SOM": 2}


def num(value: Decimal | None) -> Decimal | None:
    """Decimal via its API string (6 dp), so exports match the API exactly."""
    text = to_api(value)
    return Decimal(text) if text is not None else None


@dataclass
class AssumptionUse:
    assumption: Assumption
    version: int
    low: Decimal
    base: Decimal
    high: Decimal
    rationale: str


@dataclass
class ExportData:
    estimate: Estimate
    revision: int
    spec: dict[str, Any] | None
    results: list[EstimateResult]
    runs: list[MethodRun]
    nodes: list[CalcNode]
    inputs: list[CalcInput]
    facts: list[Fact]
    assumptions: list[AssumptionUse]
    sam_segments: list[SamSegment]
    som: Any
    narrative_html: str | None = None
    citations: dict[str, Citation] = field(default_factory=dict)  # by fact id, filled lazily

    @property
    def cited_facts(self) -> list[tuple[Fact, Citation]]:
        """(fact, citation) pairs in `facts` order; the connector-specific citation of each."""
        for f in self.facts:
            if str(f.pk) not in self.citations:
                self.citations[str(f.pk)] = cite_fact(f)
        return [(f, self.citations[str(f.pk)]) for f in self.facts]


def collect(estimate: Estimate, revision: int) -> ExportData:
    nodes = list(CalcNode.objects.filter(estimate=estimate, revision=revision).order_by("key"))
    inputs = list(
        CalcInput.objects.filter(node__in=nodes)
        .select_related("fact__source", "fact__dataset", "fact__report", "assumption")
        .order_by("id")
    )
    facts: dict[str, Fact] = {}
    uses: dict[tuple[str, int], AssumptionUse] = {}
    for item in inputs:
        if item.fact is not None:
            facts.setdefault(str(item.fact.pk), item.fact)
        if item.assumption is not None:
            a = item.assumption
            version = item.assumption_version or a.version
            if (str(a.pk), version) in uses:
                continue
            src: Any = a
            if version != a.version:
                src = AssumptionHistory.objects.filter(assumption=a, version=version).first() or a
            uses[(str(a.pk), version)] = AssumptionUse(
                a, version, src.value_low, src.value_base, src.value_high, src.rationale
            )
    results = sorted(
        EstimateResult.objects.filter(estimate=estimate, revision=revision),
        key=lambda r: _MEASURE_ORDER.get(r.measure, 9),
    )
    runs = list(
        MethodRun.objects.filter(estimate=estimate, revision=revision).order_by(
            "measure", "method", "route"
        )
    )
    narrative_html = None
    narrative = estimate.narratives.filter(revision=revision).first()
    if narrative is not None:
        from apps.estimates.narrative import render_html

        narrative_html = render_html(estimate, revision, narrative.template_text)
    return ExportData(
        estimate=estimate,
        revision=revision,
        spec=public_spec(estimate.spec),
        results=results,
        runs=runs,
        nodes=nodes,
        inputs=inputs,
        facts=sorted(facts.values(), key=lambda f: f.label),
        assumptions=sorted(uses.values(), key=lambda u: (u.assumption.key, u.version)),
        sam_segments=list(estimate.sam_segments.select_related("share_assumption")),
        som=SomSetting.objects.filter(estimate=estimate).first(),
        narrative_html=narrative_html,
    )
