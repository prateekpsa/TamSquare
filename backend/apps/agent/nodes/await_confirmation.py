"""Node 3: human checkpoint. The graph is interrupted *before* this node; it runs once the
user has confirmed codes (services.confirm_codes, which sets the status to `running` and
enqueues resume_estimate). It reloads the confirmed mappings and any spec edits."""

from __future__ import annotations

from pydantic import ValidationError

from apps.agent.llm.schemas import MarketSpec
from apps.agent.nodes import deps
from apps.agent.nodes.common import NodeFailure, StepOutput
from apps.agent.nodes.map_codes import mapping_state
from apps.agent.state import AgentState
from apps.estimates.models import CodeMapping, Estimate, EstimateStatus


def run(estimate: Estimate, state: AgentState) -> StepOutput:
    raw = estimate.spec if isinstance(estimate.spec, dict) else state.get("spec") or {}
    try:
        spec = MarketSpec.model_validate(
            {k: v for k, v in raw.items() if k in MarketSpec.model_fields}
        )
    except ValidationError as exc:
        raise NodeFailure("unprocessable_question", "the confirmed market spec is invalid") from exc
    confirmed = list(
        CodeMapping.objects.filter(estimate=estimate, confirmed=True)
        .select_related("industry_code__system")
        .order_by("geography", "-confidence")
    )
    if estimate.status != EstimateStatus.RUNNING:
        deps.set_status(estimate, EstimateStatus.RUNNING)
    mappings = [mapping_state(m) for m in confirmed]
    return StepOutput(
        update={"spec": spec.model_dump(mode="json"), "mappings": mappings},
        detail={
            "confirmed": [f"{m['geography']}:{m['system']}:{m['code']}" for m in mappings],
            "geographies": spec.geographies,
        },
    )
