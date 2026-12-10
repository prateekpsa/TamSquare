"""Node 1: question → MarketSpec (parse_question.v1)."""

from __future__ import annotations

from django.utils import timezone

from apps.agent.llm.gateway import LLMError
from apps.agent.llm.schemas import QuestionParse
from apps.agent.nodes import deps
from apps.agent.nodes.common import NodeFailure, StepOutput, llm
from apps.agent.state import AgentState
from apps.estimates.models import Estimate, EstimateStatus

PROMPT_ID = "parse_question.v1"


def run(estimate: Estimate, state: AgentState) -> StepOutput:
    if estimate.status == EstimateStatus.QUEUED:
        deps.set_status(estimate, EstimateStatus.PARSING)
    try:
        reply = llm(
            estimate,
            PROMPT_ID,
            {"untrusted_question": estimate.question, "current_year": timezone.now().year},
            QuestionParse,
        )
    except LLMError as exc:
        raise NodeFailure(
            "dependency_unavailable", "the language model did not return a market spec"
        ) from exc
    if not reply.is_market_question or reply.spec is None:
        raise NodeFailure(
            "unprocessable_question",
            "the question is not a market-sizing question",
            {"prompt_id": PROMPT_ID, "reason": reply.reason[:300]},
        )
    spec = reply.spec.model_dump(mode="json")
    estimate.spec = spec
    estimate.target_year = reply.spec.target_year
    estimate.currency = reply.spec.currency
    estimate.save(update_fields=["spec", "target_year", "currency", "updated_at"])
    return StepOutput(
        update={"spec": spec},
        detail={
            "prompt_id": PROMPT_ID,
            "geographies": reply.spec.geographies,
            "buyer_type": reply.spec.buyer_type,
            "target_year": reply.spec.target_year,
            "currency": reply.spec.currency,
        },
    )
