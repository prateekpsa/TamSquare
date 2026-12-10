"""Node 9: triangulation and grading already ran inside the calculation pipeline; this node
records them (method weights, grades, lineage check) and fails the estimate with
`insufficient_data` when no method could set a central value."""

from __future__ import annotations

from apps.agent.nodes.common import NodeFailure, StepOutput
from apps.agent.state import AgentState
from apps.calc.lineage import verify_lineage
from apps.estimates.models import Estimate, MethodRun


def run(estimate: Estimate, state: AgentState) -> StepOutput:
    if state.get("insufficient") or state.get("revision") is None:
        raise NodeFailure(
            "insufficient_data",
            "no method has evidence strong enough to set a central value",
            {"reason": state.get("insufficient") or "no calculation"},
        )
    revision = int(state["revision"] or 0)
    if "TAM" not in (state.get("results") or {}):
        raise NodeFailure("insufficient_data", "no TAM result", {"revision": revision})
    runs = MethodRun.objects.filter(estimate=estimate, revision=revision).order_by(
        "measure", "method"
    )
    report = verify_lineage(estimate, revision)
    return StepOutput(
        detail={
            "revision": revision,
            "methods": [
                {
                    "measure": r.measure,
                    "method": r.method,
                    "status": r.status,
                    "weight": str(r.weight) if r.weight is not None else None,
                    "grade": r.grade,
                }
                for r in runs
            ],
            "grades": {m: v["grade"] for m, v in (state.get("results") or {}).items()},
            "lineage_ok": report.ok,
            "lineage_problems": report.problems[:20],
        }
    )
