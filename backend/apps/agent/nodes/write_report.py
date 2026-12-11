"""Node 10: narrative (write_report.v2) with placeholders only, checked by the citation
validator; regenerated up to 2 times, then a template-only summary. Completes the estimate."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from apps.agent.citation_validator import revision_fact_ids
from apps.agent.llm.gateway import LLMError
from apps.agent.llm.schemas import NarrativeDraft
from apps.agent.nodes import deps
from apps.agent.nodes.common import StepOutput, last_model, llm, market_spec
from apps.agent.state import AgentState
from apps.estimates.models import Estimate, EstimateResult, EstimateStatus, MethodRun
from apps.ledger.models import Fact

PROMPT_ID = "write_report.v2"
MAX_REGENERATIONS = 2
METHOD_WORDS = {
    "bottom_up": "bottom-up",
    "top_down": "top-down",
    "supply_side": "supply-side",
    "trade_flow": "trade-flow",
    "published": "published-estimate",
}


def template_summary(estimate: Estimate, revision: int, measures: list[str]) -> NarrativeDraft:
    """No numbers except placeholders, so it always passes the validator."""
    runs = MethodRun.objects.filter(
        estimate=estimate, revision=revision, measure="TAM", status="succeeded"
    )
    words = sorted({METHOD_WORDS.get(r.method, r.method) for r in runs if r.weight})
    paragraphs = [
        "The base-case total addressable market is {{result:TAM.base}}, within a range of "
        "{{result:TAM.low}} to {{result:TAM.high}}."
    ]
    if words:
        paragraphs.append(
            "The central value combines the "
            + ", ".join(words)
            + " method"
            + ("s" if len(words) > 1 else "")
            + ", weighted by source tier and data age."
        )
    if "SAM" in measures:
        paragraphs.append(
            "The serviceable addressable market is {{result:SAM.base}} "
            "({{result:SAM.low}} to {{result:SAM.high}})."
        )
    if "SOM" in measures:
        paragraphs.append(
            "The serviceable obtainable market is {{result:SOM.base}} "
            "({{result:SOM.low}} to {{result:SOM.high}})."
        )
    paragraphs.append(
        "Every figure links to its official source or to a stated assumption that can be edited."
    )
    return NarrativeDraft(paragraphs=paragraphs)


MAX_REPORT_FACTS = 8
SHORT_LABEL = 80


def _assumption_uses(estimate: Estimate, revision: int) -> dict[str, str]:
    """Assumption key → where it is used, e.g. "TAM bottom-up (in the central value)" or
    "TAM published-estimate (comparison only, not in the central value)". Without this the
    writer attributes every assumption to every method (a published figure's scope match read
    as a bottom-up input)."""
    weights = {
        r.method: r.weight
        for r in MethodRun.objects.filter(
            estimate=estimate, revision=revision, measure="TAM", status="succeeded"
        )
    }
    uses: dict[str, list[str]] = {}
    plan = (estimate.spec or {}).get("method_plan") or {}
    for m in plan.get("methods", []) if isinstance(plan, dict) else []:
        method = m.get("method", "")
        role = (
            "in the central value"
            if weights.get(method)
            else "comparison only, not in the central value"
        )
        where = f"TAM {METHOD_WORDS.get(method, method)} ({role})"
        for refs in (m.get("inputs") or {}).values():
            for ref in refs:
                key = ref.get("assumption") if isinstance(ref, dict) else None
                if key and where not in uses.setdefault(key, []):
                    uses[key].append(where)
    out = {k: "; ".join(v) for k, v in uses.items()}
    for a in estimate.assumptions.all():
        if a.key.startswith("sam_share_"):
            out.setdefault(a.key, "SAM (share of the TAM)")
        elif a.key == "som_share":
            out.setdefault(a.key, "SOM (share of the SAM)")
    return out


def _variables(estimate: Estimate, state: AgentState, revision: int) -> dict[str, Any]:
    """Only result placeholders and short labels: small enough for a local model on CPU."""
    spec = market_spec(state)
    results = state.get("results") or {}
    fact_ids = revision_fact_ids(estimate, revision)
    uses = _assumption_uses(estimate, revision)
    facts = [
        {"placeholder": f"{{{{fact:{f.pk}}}}}", "label": f.label[:SHORT_LABEL], "tier": f.tier}
        for f in Fact.objects.filter(pk__in=fact_ids).order_by("tier", "label")[:MAX_REPORT_FACTS]
    ]
    return {
        "untrusted_question": estimate.question,
        "untrusted_market": {"product": spec.product, "geographies": spec.geographies},
        "results": [
            {
                "measure": m,
                "placeholders": {p: f"{{{{result:{m}.{p}}}}}" for p in ("low", "base", "high")},
                "grade": r["grade"],
                "methods_disagree": r["divergence_flag"],
            }
            for m, r in results.items()
        ],
        "methods": sorted(
            {
                (
                    METHOD_WORDS.get(r.method, r.method)
                    if r.measure == "TAM"
                    else f"{r.measure} {METHOD_WORDS.get(r.method, r.method)}"
                )
                for r in MethodRun.objects.filter(
                    estimate=estimate, revision=revision, status="succeeded"
                )
                if r.weight
            }
        ),
        "assumptions": [
            {
                "label": a.label[:SHORT_LABEL],
                "placeholder": f"{{{{assumption:{a.key}.base}}}}",
                "used_in": uses.get(a.key, "unknown"),
            }
            for a in estimate.assumptions.order_by("key")
        ],
        "facts": facts,
    }


def run(estimate: Estimate, state: AgentState) -> StepOutput:
    revision = int(state.get("revision") or estimate.current_revision)
    detail = write_narrative(estimate, state, revision)
    return StepOutput(detail=detail, status_after=EstimateStatus.COMPLETED)


def state_from_db(estimate: Estimate, revision: int) -> AgentState:
    """The parts of the graph state write_report reads, rebuilt from a stored revision."""
    results = {
        r.measure: {"grade": r.grade, "divergence_flag": r.divergence_flag}
        for r in EstimateResult.objects.filter(estimate=estimate, revision=revision)
    }
    return {"spec": dict(estimate.spec or {}), "results": results, "revision": revision}


def write_narrative(
    estimate: Estimate,
    state: AgentState,
    revision: int,
    still_current: Callable[[], bool] = lambda: True,
) -> dict[str, Any]:
    """LLM draft, citation validator, up to 2 regenerations, then the template; stores it.

    `still_current` is asked before storing: a regeneration for a superseded revision stops.
    """
    measures = list((state.get("results") or {}).keys())
    variables = _variables(estimate, state, revision)
    draft: NarrativeDraft | None = None
    problems: list[str] = []
    attempts = 0
    for _ in range(1 + MAX_REGENERATIONS):
        attempts += 1
        try:
            candidate = llm(
                estimate,
                PROMPT_ID,
                {**variables, "validation_problems": problems[:10]},
                NarrativeDraft,
            )
        except LLMError:
            problems = ["language model unavailable"]
            break
        problems = deps.validate_narrative(estimate, revision, candidate)
        if not problems:
            draft = candidate
            break
    fallback = draft is None
    model = last_model() if draft is not None else "template"
    if draft is None:
        draft = template_summary(estimate, revision, measures)
    stored = still_current()
    if stored:
        deps.store_narrative(estimate, revision, draft, model_name=model)
    return {
        "prompt_id": PROMPT_ID,
        "attempts": attempts,
        "template_fallback": fallback,
        "last_problems": problems[:5] if fallback else [],
        "stored": stored,
    }
