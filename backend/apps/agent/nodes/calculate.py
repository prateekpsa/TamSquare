"""Node 8: bind method drafts to facts and assumptions (deterministic), store
Estimate.spec["method_plan"] and run apps.calc.pipeline.run_calculation (no AI)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from apps.agent.nodes import deps
from apps.agent.nodes.common import NodeFailure, StepOutput
from apps.agent.state import AgentState
from apps.calc.triangulate import InsufficientEvidence
from apps.estimates.models import Estimate
from apps.ledger.models import AssumptionOrigin
from apps.ledger.services import create_assumption

# Methods whose main input is an industry or company aggregate (output, receipts, trade value,
# supplier revenue, a published figure of another scope): without this share the result would
# be the raw total, not the product market, so such a plan entry is rejected.
SHARE_ROLE = {
    "trade_flow": "product_share",
    "supply_side": "product_share",
    "published": "scope_adjustment",
}


def build_method_plan(
    drafts: list[dict[str, Any]], assumption_keys: set[str], geographies: list[str]
) -> tuple[dict[str, Any], list[str]]:
    notes: list[str] = []
    by_method: dict[str, list[dict[str, Any]]] = {}
    for d in drafts:
        inputs: dict[str, list[dict[str, str]]] = {
            role: [{"fact": fid} for fid in ids] for role, ids in d["facts"].items()
        }
        ok = True
        for slot in d["slots"]:
            if slot["key"] in assumption_keys:
                inputs.setdefault(slot["role"], []).append({"assumption": slot["key"]})
            elif slot["required"]:
                notes.append(f"{d['method']} {d['geography']}: assumption {slot['key']} missing")
                ok = False
        share = SHARE_ROLE.get(d["method"])
        no_trade = not (inputs.get("imports") or inputs.get("exports"))
        if ok and d["method"] == "trade_flow" and no_trade:
            # Production + imports − exports is only meaningful for HS-coded physical goods.
            notes.append(
                f"trade_flow {d['geography']}: dropped, no HS-coded import or export data; "
                "trade flow applies to physical goods only"
            )
            ok = False
        if ok and share and not any("assumption" in r for r in inputs.get(share, [])):
            notes.append(
                f"{d['method']} {d['geography']}: dropped, no {share} assumption; the result "
                "would be an unnarrowed industry total"
            )
            ok = False
        if ok:
            by_method.setdefault(d["method"], []).append(
                {
                    "method": d["method"],
                    "formula_id": d["formula_id"],
                    "geography": d["geography"],
                    "inputs": inputs,
                }
            )
    methods: list[dict[str, Any]] = []
    fx: dict[tuple[str, str], dict[str, Any]] = {}
    adjust: dict[str, dict[str, Any]] = {}
    for method, entries in by_method.items():
        if {e["geography"] for e in entries} != set(geographies):
            notes.append(f"{method} skipped: not every geography has its inputs")
            continue
        methods.extend(entries)
        kept = {(e["method"], e["geography"]) for e in entries}
        for d in drafts:
            if (d["method"], d["geography"]) in kept:
                # One rate per currency pair (the pipeline keys fx entries by pair).
                for entry in d.get("fx") or []:
                    fx.setdefault((entry["from"], entry["to"]), entry)
                # A published figure for another year than the target: the pipeline brings it
                # to the target year with the report's growth rate (a traced node).
                if d.get("adjust"):
                    a = d["adjust"]
                    adjust.setdefault(
                        a["fact"],
                        {
                            "fact": a["fact"],
                            "growth": {"fact": a["growth"]},
                            "years": {"assumption": a["years_key"]},
                        },
                    )
    return {"methods": methods, "fx": list(fx.values()), "adjust": list(adjust.values())}, notes


def ensure_year_offsets(estimate: Estimate, drafts: list[dict[str, Any]]) -> None:
    """The years between a published figure's year and the target year, as an assumption
    (origin default): calendar arithmetic that stays visible in the lineage and can be reviewed."""
    for d in drafts:
        a = d.get("adjust")
        if not a or estimate.assumptions.filter(key=a["years_key"]).exists():
            continue
        years = Decimal(int(a["years"]))
        create_assumption(
            estimate=estimate,
            key=a["years_key"],
            label=f"Years from the published figure's year ({a['figure_year']}) to the "
            f"target year ({a['target_year']})",
            unit="count",
            low=years,
            base=years,
            high=years,
            rationale=f"Calendar arithmetic, not a judgement: target year {a['target_year']} "
            f"minus the year of the published figure ({a['figure_year']}). A negative number "
            "means the figure is for a later year and is discounted back to the target year "
            "with the report's stated growth rate.",
            origin=AssumptionOrigin.DEFAULT,
        )


def _result_json(result: Any) -> dict[str, Any]:
    return {
        "low": str(result.value_low),
        "base": str(result.value_base),
        "high": str(result.value_high),
        "currency": result.currency,
        "grade": result.grade,
        "divergence_flag": result.divergence_flag,
        "divergence_driver": result.divergence_driver,
    }


def run(estimate: Estimate, state: AgentState) -> StepOutput:
    spec = state.get("spec") or {}
    ensure_year_offsets(estimate, state.get("selection", []))
    plan, notes = build_method_plan(
        state.get("selection", []),
        set(estimate.assumptions.values_list("key", flat=True)),
        list(spec.get("geographies") or []),
    )
    estimate.spec = {**(estimate.spec or {}), "method_plan": plan}
    estimate.save(update_fields=["spec", "updated_at"])
    detail: dict[str, Any] = {
        "methods": sorted({m["method"] for m in plan["methods"]}),
        "notes": notes,
    }
    if not plan["methods"]:
        reason = "no method has the facts and assumptions it needs"
        return StepOutput(
            update={"insufficient": reason}, detail={**detail, "insufficient": reason}
        )
    try:
        outcome = deps.run_calculation(estimate)
    except InsufficientEvidence as exc:
        reason = str(exc)[:500]
        return StepOutput(
            update={"insufficient": reason}, detail={**detail, "insufficient": reason}
        )
    except ValueError as exc:  # PlanError / CalcError
        raise NodeFailure("internal_error", f"calculation failed: {str(exc)[:300]}") from exc
    results = {m: _result_json(r) for m, r in outcome.results.items()}
    return StepOutput(
        update={"revision": outcome.revision, "results": results, "insufficient": None},
        detail={**detail, "revision": outcome.revision, "problems": list(outcome.problems)[:20]},
        events=[("results_ready", {"revision": outcome.revision})],
    )
