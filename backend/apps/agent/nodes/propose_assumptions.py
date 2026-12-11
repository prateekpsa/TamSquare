"""Node 7: assumptions for every gap (propose_assumptions.v2).

The slots come from nodes/binding.py (deterministic); the LLM only fills values, ranges and
rationale. Each slot shows the official value it multiplies and the implied result formula
(never another method's result, so methods stay independent). Proposals for unknown keys,
with the wrong unit or currency, or a share above the slot's hard bound (max_percent) are
rejected with the reason; rejected slots are asked once more with those reasons, then left
missing (calculate drops the method). supporting_fact_ids must be facts gathered in this run.
Created with origin `agent` (shown and editable as assumptions). Niche shares are linked to
their code mappings; SAM segment and SOM shares are attached to SamSegment / SomSetting rows.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.db import transaction

from apps.agent.llm.gateway import LLMError
from apps.agent.llm.schemas import AssumptionProposal, AssumptionProposals, MarketSpec
from apps.agent.nodes import binding
from apps.agent.nodes.common import StepOutput, geo_key, llm, market_spec, untrusted_market
from apps.agent.state import AgentState
from apps.estimates.models import CodeMapping, Estimate, SamSegment, SomSetting
from apps.ledger.models import AssumptionOrigin, Fact
from apps.ledger.services import create_assumption

PROMPT_ID = "propose_assumptions.v2"


def _sam_som_slots(spec: MarketSpec) -> dict[str, dict[str, Any]]:
    slots: dict[str, dict[str, Any]] = {}
    for seg in spec.sam_segments:
        key = f"sam_share_{seg.dimension}"
        slots[key] = {
            "key": key,
            "label": f"Share of the TAM in the served {seg.dimension.replace('_', ' ')} "
            f"segment(s): {', '.join(seg.values)[:200]}",
            "unit": "percent",
            "currency": None,
            "geography": None,
            "purpose": "Serviceable share of the total market (SAM = TAM × segment shares).",
        }
    if spec.sam_segments:
        slots["som_share"] = {
            "key": "som_share",
            "label": f"Share of the SAM achievable within {spec.som.horizon_years} years",
            "unit": "percent",
            "currency": None,
            "geography": None,
            "purpose": "Obtainable share for a new entrant (SOM = SAM × achievable share).",
        }
    return slots


MAX_EVIDENCE_FACTS = 12


def _fact_context(
    state: AgentState, drafts: list[dict[str, Any]], wanted: set[str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Compact rows (id, label, value, unit, period, tier) for the facts that matter to the
    missing assumptions only: the official facts their methods use, and the web evidence."""
    refs = {r["id"]: r for r in state.get("facts", [])}
    used = {
        fid
        for d in drafts
        if any(s["key"] in wanted for s in d["slots"])
        for ids in d["facts"].values()
        for fid in ids
    }
    evidence_ids = [i for i, r in refs.items() if r["category"] != "official"]
    ids = [i for i in refs if i in used] + evidence_ids[:MAX_EVIDENCE_FACTS]
    official: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for f in Fact.objects.filter(pk__in=ids):
        row = {
            "id": str(f.pk),
            "label": f.label[:120],
            "value": str(f.value.normalize()),
            "unit": f.currency if f.unit == "money" and f.currency else f.unit,
            "period": f.period_label,
            "tier": f.tier,
        }
        if refs[str(f.pk)]["category"] == "official":
            official.append(row)
        else:
            evidence.append(row)
    return official, evidence


MINIMAL_SLOT_FIELDS = (
    "key", "label", "unit", "currency", "geography", "applies_to", "implied_value", "max_percent",
    "min_percent",
)  # fmt: skip


def _minimal_slots(wanted: dict[str, dict[str, Any]], required: set[str]) -> list[dict[str, Any]]:
    """Retry prompt: only the required keys, with no purpose text (magnitudes and bounds kept
    so the model can still check its shares)."""
    keys = [k for k in wanted if k in required] or list(wanted)
    return [{k: wanted[key][k] for k in MINIMAL_SLOT_FIELDS if k in wanted[key]} for key in keys]


def _check(proposal: AssumptionProposal, slot: dict[str, Any] | None) -> str | None:
    if slot is None:
        return "not a requested assumption"
    if proposal.unit != slot["unit"]:
        return f"unit {proposal.unit} instead of {slot['unit']}"
    if slot["unit"] == "money" and proposal.currency != slot["currency"]:
        return f"currency {proposal.currency} instead of {slot['currency']}"
    if slot["unit"] == "percent" and (proposal.low < 0 or proposal.high > 100):
        return "percent outside 0–100"
    bound = slot.get("max_percent")
    if slot["unit"] == "percent" and bound is not None and proposal.high > bound:
        return (
            f"share out of bounds: high {proposal.high.normalize():f}% exceeds the "
            f"{bound}% maximum for this kind of share ({slot['label'][:120]})"
        )
    floor = slot.get("min_percent")
    if slot["unit"] == "percent" and floor is not None and proposal.base < floor:
        return (
            f"share too low: base {proposal.base.normalize():f}% is under the {floor}% minimum "
            f"for a product that is the main output of the industry ({slot['label'][:120]})"
        )
    return None


UNANCHORED_MIN_SPREAD = Decimal(2)  # high / low of an assumption no gathered fact supports


def widen_unanchored(
    p: AssumptionProposal, slot: dict[str, Any] | None, anchored: bool
) -> AssumptionProposal:
    """An assumption with no supporting fact is a guess: its range must say so. When high / low
    is under 2×, low and high are moved out symmetrically (in ratio) around the base, within the
    slot's bounds, and the rationale records it. Shares are not widened past 0–100 or the
    slot's own bounds."""
    if anchored or p.low <= 0 or p.high / p.low >= UNANCHORED_MIN_SPREAD:
        return p
    factor = UNANCHORED_MIN_SPREAD.sqrt()
    low, high = min(p.low, p.base / factor), max(p.high, p.base * factor)
    if p.unit == "percent":
        ceiling = Decimal((slot or {}).get("max_percent") or 100)
        floor = Decimal((slot or {}).get("min_percent") or 0)
        high = max(p.high, min(high, ceiling))
        low = min(p.low, max(low, floor))
    note = " Range widened (to at least 2× from low to high) because no gathered fact supports it."
    return p.model_copy(
        update={
            "low": low.quantize(Decimal("0.0001")),
            "high": high.quantize(Decimal("0.0001")),
            "rationale": (p.rationale + note)[:2000],
        }
    )


def _screen(
    proposals: list[AssumptionProposal],
    slots: dict[str, dict[str, Any]],
    taken: set[str],
    rejected: list[dict[str, str]],
    attempt: int,
) -> dict[str, AssumptionProposal]:
    """Valid proposals by key; the others are appended to `rejected` with the reason."""
    accepted: dict[str, AssumptionProposal] = {}
    for p in proposals:
        problem = _check(p, slots.get(p.key))
        if problem is None and (p.key in taken or p.key in accepted):
            problem = "duplicate"
        if problem:
            rejected.append({"key": p.key, "reason": problem, "attempt": str(attempt)})
        else:
            accepted[p.key] = p
    return accepted


def run(estimate: Estimate, state: AgentState) -> StepOutput:
    spec = market_spec(state)
    selection = binding.select(
        spec,
        state.get("method_plan", []),
        state.get("facts", []),
        state.get("mappings", []),
        principal=(estimate.spec or {}).get("principal_codes") or [],
    )
    slots = {**selection.slots, **_sam_som_slots(spec)}
    existing = {a.key: a for a in estimate.assumptions.all()}
    wanted = {k: s for k, s in slots.items() if k not in existing}
    rejected: list[dict[str, str]] = []
    retried: list[str] = []
    dropped_ids: list[str] = []
    note = None
    accepted: dict[str, AssumptionProposal] = {}
    if wanted:
        official, evidence = _fact_context(state, selection.drafts, set(wanted))
        base = {
            "untrusted_question": estimate.question,
            "untrusted_market": untrusted_market(spec),
        }
        proposals: list[AssumptionProposal] | None = None
        try:
            reply = llm(
                estimate,
                PROMPT_ID,
                {
                    **base,
                    "slots": list(wanted.values()),
                    "official_facts": official,
                    "untrusted_evidence": evidence,
                    "feedback": [],
                },
                AssumptionProposals,
            )
            proposals = list(reply.assumptions)
        except LLMError:
            # One retry with the smallest prompt: required keys only, no facts.
            required = {
                s["key"] for d in selection.drafts for s in d["slots"] if s["required"]
            } | set(_sam_som_slots(spec))
            try:
                reply = llm(
                    estimate,
                    PROMPT_ID,
                    {
                        **base,
                        "slots": _minimal_slots(wanted, required),
                        "official_facts": [],
                        "untrusted_evidence": [],
                        "feedback": [],
                    },
                    AssumptionProposals,
                )
                proposals = list(reply.assumptions)
                note = "first attempt failed; retried with the required keys only"
            except LLMError:
                note = "language model unavailable; no assumptions proposed"
        if proposals is not None:
            accepted = _screen(proposals, wanted, set(existing), rejected, attempt=1)
            # Requested slots whose proposal was invalid (e.g. a share above its bound) are
            # asked once more with the reasons; still invalid, they stay missing and
            # calculate drops the method that needs them.
            retried = sorted(
                {r["key"] for r in rejected if r["key"] in wanted and r["key"] not in accepted}
            )
            if retried:
                feedback = [r for r in rejected if r["key"] in retried]
                try:
                    reply = llm(
                        estimate,
                        PROMPT_ID,
                        {
                            **base,
                            "slots": [wanted[k] for k in retried],
                            "official_facts": official,
                            "untrusted_evidence": evidence,
                            "feedback": feedback,
                        },
                        AssumptionProposals,
                    )
                    again = _screen(
                        [p for p in reply.assumptions if p.key in retried],
                        wanted,
                        set(existing) | set(accepted),
                        rejected,
                        attempt=2,
                    )
                    accepted.update(again)
                except LLMError:
                    note = "retry of rejected proposals failed"
    run_fact_ids = {r["id"] for r in state.get("facts", [])}
    created: list[str] = []
    with transaction.atomic():
        for p in accepted.values():
            ids = [i for i in p.supporting_fact_ids if i in run_fact_ids]
            dropped_ids += [i for i in p.supporting_fact_ids if i not in run_fact_ids]
            p = widen_unanchored(p, slots.get(p.key), bool(ids))
            existing[p.key] = create_assumption(
                estimate=estimate,
                key=p.key,
                label=p.label,
                unit=p.unit,
                currency=p.currency if p.unit == "money" else None,
                low=p.low,
                base=p.base,
                high=p.high,
                rationale=p.rationale,
                origin=AssumptionOrigin.AGENT,
                supporting_facts=list(Fact.objects.filter(pk__in=ids)),
            )
            created.append(p.key)
        _link(estimate, spec, existing)
    missing = sorted(k for k in slots if k not in existing)
    return StepOutput(
        update={"selection": selection.drafts, "assumption_keys": sorted(existing)},
        detail={
            "prompt_id": PROMPT_ID,
            "created": created,
            "rejected": rejected,
            "retried": retried,
            "missing": missing,
            "dropped_fact_ids": len(dropped_ids),
            "selection_notes": selection.notes,
            **({"note": note} if note else {}),
        },
    )


def _link(estimate: Estimate, spec: MarketSpec, assumptions: dict[str, Any]) -> None:
    for m in CodeMapping.objects.filter(estimate=estimate, confirmed=True, is_niche=True):
        a = assumptions.get(f"niche_share_{geo_key(m.geography)}")
        if a is not None and m.niche_share_assumption_id != a.pk:
            m.niche_share_assumption = a
            m.save(update_fields=["niche_share_assumption", "updated_at"])
    for seg in spec.sam_segments:
        a = assumptions.get(f"sam_share_{seg.dimension}")
        if a is not None:
            SamSegment.objects.update_or_create(
                estimate=estimate,
                dimension=seg.dimension,
                defaults={"values": seg.values, "share_assumption": a},
            )
    som = assumptions.get("som_share")
    if som is not None:
        SomSetting.objects.update_or_create(
            estimate=estimate,
            defaults={"horizon_years": spec.som.horizon_years, "share_assumption": som},
        )
