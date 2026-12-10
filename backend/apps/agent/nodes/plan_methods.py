"""Node 4: choose TAM methods (plan_methods.v1), constrained to registered formulas.

Any method whose formula is not registered for TAM (or whose formula computes another method)
is dropped. trade_flow is dropped unless a confirmed code is a goods-producing industry or an
HS code (a physical good; binding also requires HS-coded trade facts). Without a usable reply
the deterministic default plan is used. The published method is always kept, so published
figures are shown as comparisons (tier D at weight 0).
"""

from __future__ import annotations

from typing import Any

from apps.agent.llm.gateway import LLMError
from apps.agent.llm.schemas import MethodPlan
from apps.agent.nodes import deps
from apps.agent.nodes.binding import goods_producing
from apps.agent.nodes.common import StepOutput, llm, market_spec, untrusted_market
from apps.agent.nodes.fetch_official import sources_for
from apps.agent.state import AgentState, PlannedMethodState
from apps.calc.formulas.registry import Formula, all_formulas
from apps.estimates.models import Estimate

PROMPT_ID = "plan_methods.v1"

DEFAULT_PLAN: tuple[tuple[str, str, str], ...] = (
    ("bottom_up", "bottom_up.v1", "Buyers from official counts × adoption × annual spend."),
    ("top_down", "top_down.v1", "Buyer industry revenue × share spent on the product."),
    ("supply_side", "supply_side.v1", "Seller industry revenue × share from this product."),
    ("published", "published.v1", "Published market estimates, shown for comparison."),
)


def tam_formulas() -> dict[str, Formula]:
    return {fid: f for fid, f in all_formulas().items() if f.measure == "TAM" and f.route is None}


def _formula_catalogue(formulas: dict[str, Formula]) -> list[dict[str, Any]]:
    return [
        {
            "formula_id": f.id,
            "method": f.method,
            "label": f.label,
            "expression": f.expression,
            "inputs": [
                {"role": s.role, "label": s.label, "units": sorted(s.units), "required": s.required}
                for s in f.inputs
            ],
        }
        for f in formulas.values()
    ]


def run(estimate: Estimate, state: AgentState) -> StepOutput:
    spec = market_spec(state)
    formulas = tam_formulas()
    available = deps.available_connectors()
    sources = {
        g: [s for s in sources_for(g, spec, trade=True) if s in available] for g in spec.geographies
    }
    plan: list[PlannedMethodState] = []
    rejected: list[str] = []
    note = None
    try:
        reply = llm(
            estimate,
            PROMPT_ID,
            {
                "untrusted_market": untrusted_market(spec),
                "formulas": _formula_catalogue(formulas),
                "codes": [
                    {k: m[k] for k in ("geography", "system", "code", "title", "is_niche")}
                    for m in state.get("mappings", [])
                ],
                "sources": sources,
            },
            MethodPlan,
        )
    except LLMError:
        reply, note = None, "language model unavailable; default plan used"
    for planned in reply.methods if reply else []:
        formula = formulas.get(planned.formula_id)
        if formula is None or formula.method != planned.method:
            rejected.append(f"{planned.method}:{planned.formula_id}")
        elif all(p["method"] != planned.method for p in plan):
            plan.append(
                PlannedMethodState(
                    method=planned.method,
                    formula_id=planned.formula_id,
                    rationale=planned.rationale,
                )
            )
    physical = any(goods_producing(m["system"], m["code"]) for m in state.get("mappings", []))
    dropped: list[str] = []
    if not physical and any(p["method"] == "trade_flow" for p in plan):
        plan = [p for p in plan if p["method"] != "trade_flow"]
        dropped.append(
            "trade_flow: no confirmed code is an agriculture, mining or manufacturing industry "
            "or an HS code; production + imports − exports applies to physical goods only"
        )
    if not plan:
        note = note or "no valid method in the reply; default plan used"
        plan = [
            PlannedMethodState(method=m, formula_id=f, rationale=r)
            for m, f, r in DEFAULT_PLAN
            if f in formulas
        ]
    if all(p["method"] != "published" for p in plan) and "published.v1" in formulas:
        plan.append(
            PlannedMethodState(
                method="published",
                formula_id="published.v1",
                rationale="Published market estimates, shown for comparison.",
            )
        )
    return StepOutput(
        update={"method_plan": plan},
        detail={
            "prompt_id": PROMPT_ID,
            "methods": [p["formula_id"] for p in plan],
            "rejected": rejected,
            **({"dropped": dropped} if dropped else {}),
            **({"note": note} if note else {}),
        },
    )
