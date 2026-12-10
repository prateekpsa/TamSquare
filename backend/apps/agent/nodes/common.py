"""Shared node plumbing: step events, cancellation checks, failures, LLM calls.

Every node is a function `(estimate, state) -> StepOutput`. `as_node` wraps it so that:
- cancellation is checked before the step starts (events.is_cancelled);
- step_started / step_finished events are written around it;
- a NodeFailure marks the step and the estimate failed with its error code;
- any other exception marks them failed with `internal_error` (details only in logs).
A failed or cancelled node sets `halt`, and the graph routes to END.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from apps.agent.llm.gateway import get_gateway
from apps.agent.llm.schemas import MarketSpec
from apps.agent.nodes import deps
from apps.agent.state import AgentState
from apps.estimates.models import Estimate, EstimateStatus, StepStatus
from core.logging import get_logger

log = get_logger(__name__)


class NodeFailure(Exception):
    """The estimate cannot continue; error_code is stored on the estimate."""

    def __init__(self, error_code: str, message: str, detail: dict[str, Any] | None = None):
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.detail = detail or {}


class Cancelled(Exception):
    """The user cancelled the estimate while a step was running."""


@dataclass
class StepOutput:
    update: dict[str, Any] = field(default_factory=dict)
    detail: dict[str, Any] = field(default_factory=dict)
    status_after: str | None = None  # estimate status to set after the step is recorded
    events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)


NodeFn = Callable[[Estimate, AgentState], StepOutput]


def check_cancelled(estimate: Estimate) -> None:
    if deps.is_cancelled(str(estimate.pk)):
        raise Cancelled()


def as_node(step: str, fn: NodeFn) -> Callable[[AgentState], dict[str, Any]]:
    def node(state: AgentState) -> dict[str, Any]:
        estimate_id = state["estimate_id"]
        if deps.is_cancelled(estimate_id):
            return {"halt": "cancelled"}
        estimate = Estimate.objects.get(pk=estimate_id)
        deps.step_started(estimate, step)
        try:
            out = fn(estimate, state)
        except Cancelled:
            deps.step_finished(
                estimate, step, status=StepStatus.SKIPPED, detail={"cancelled": True}
            )
            return {"halt": "cancelled"}
        except NodeFailure as failure:
            return _fail(estimate, step, failure)
        except Exception as exc:
            log.exception("agent_step_error", step=step, estimate=estimate_id)
            return _fail(
                estimate,
                step,
                NodeFailure("internal_error", f"{step} failed ({type(exc).__name__})"),
            )
        deps.step_finished(estimate, step, status=StepStatus.SUCCEEDED, detail=out.detail)
        for event_type, data in out.events:
            deps.publish(estimate_id, event_type, data)
        if out.status_after:
            estimate.refresh_from_db(fields=["status"])
            if estimate.status != EstimateStatus.CANCELLED:
                deps.set_status(estimate, out.status_after)
        return out.update

    node.__name__ = step
    return node


def _fail(estimate: Estimate, step: str, failure: NodeFailure) -> dict[str, Any]:
    detail = {"error_code": failure.error_code, "message": failure.message, **failure.detail}
    deps.step_finished(estimate, step, status=StepStatus.FAILED, detail=detail)
    estimate.refresh_from_db(fields=["status"])
    if estimate.status == EstimateStatus.CANCELLED:
        return {"halt": "cancelled"}
    deps.set_status(estimate, EstimateStatus.FAILED, error_code=failure.error_code)
    return {
        "halt": "failed",
        "error_code": failure.error_code,
        "errors": [f"{step}: {failure.message}"],
    }


def llm[M: BaseModel](
    estimate: Estimate, prompt_id: str, variables: Mapping[str, Any], schema: type[M]
) -> M:
    return get_gateway().structured(
        prompt_id, variables, schema, confidentiality=estimate.confidentiality
    )


def last_model() -> str:
    return str(getattr(get_gateway(), "last_model", "") or "unknown")


def market_spec(state: AgentState) -> MarketSpec:
    spec = state.get("spec")
    if not spec:
        raise NodeFailure("internal_error", "the market spec is missing")
    return MarketSpec.model_validate(
        {k: v for k, v in spec.items() if k in MarketSpec.model_fields}
    )


def untrusted_market(spec: MarketSpec) -> dict[str, Any]:
    """Spec fields written from the user's free text: passed to prompts as untrusted data."""
    return {
        "product": spec.product,
        "buyer_type": spec.buyer_type,
        "buyer_description": spec.buyer_description,
        "geographies": spec.geographies,
        "target_year": spec.target_year,
        "currency": spec.currency,
        "search_terms": spec.search_terms,
    }


def geo_key(geography: str) -> str:
    """'US' → 'us', 'US-CA' → 'us_ca' (assumption-key suffix)."""
    return geography.lower().replace("-", "_")
