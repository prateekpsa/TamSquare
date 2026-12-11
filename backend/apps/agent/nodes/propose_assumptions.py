"""Node 7: assumptions for every gap (propose_assumptions.v3).

The slots come from nodes/binding.py (deterministic); the LLM only fills values, ranges and
rationale. Each slot shows the official value it multiplies and the implied result formula
(never another method's result, so methods stay independent). Proposals for unknown keys,
with the wrong unit or currency, or a share above the slot's hard bound (max_percent) are
rejected with the reason; rejected slots are asked once more with those reasons, then left
missing (calculate drops the method). supporting_fact_ids must be facts gathered in this run.
Created with origin `agent` (shown and editable as assumptions). Niche shares are linked to
their code mappings; SAM segment and SOM shares are attached to SamSegment / SomSetting rows.

Independence of the methods (the point of triangulating):
- Published market-size figures are not shown to the model as evidence (only the
  scope_adjustment slot mentions the figure, to judge scope).
- Circularity check: when the result a method would give with the proposed values is within
  CIRCULAR_TOLERANCE of the published figure and nothing independent supports the value, or
  the model says it derived the value from the published figure (or its rationale talks about
  it while the result is near it), the proposal is rejected with that reason and asked again;
  if it is still circular the slot stays missing and calculate drops the method, so a method
  that only repeats the published figure never gets a vote of its own.
- Anchoring: a cited fact only counts when it is independent (not the value the slot
  multiplies, not a published market figure). Assumptions without such a fact are unanchored
  priors: their rationale says so, their range is at least UNANCHORED_MIN_SPREAD wide, and the
  grade treats the methods that use them as no better than tier C (apps/calc/grading.py).
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from django.db import transaction

from apps.agent.llm.gateway import LLMError
from apps.agent.llm.schemas import AssumptionProposal, AssumptionProposals, MarketSpec
from apps.agent.nodes import binding
from apps.agent.nodes.common import StepOutput, geo_key, llm, market_spec, untrusted_market
from apps.agent.state import AgentState
from apps.calc.formulas.registry import get_formula
from apps.calc.ranges import Range
from apps.estimates.models import CodeMapping, Estimate, SamSegment, SomSetting
from apps.ledger.models import Assumption, AssumptionOrigin, Fact
from apps.ledger.services import create_assumption

PROMPT_ID = "propose_assumptions.v3"
MARKET_SIZE = "market_size"  # evidence category of published market sizes and growth rates
# Implied result this close to the published figure, with nothing independent behind the
# value, means the value was back-solved from it.
CIRCULAR_TOLERANCE = Decimal("0.05")
# A rationale that talks about the published figure, with the result this near it.
CIRCULAR_TEXT_TOLERANCE = Decimal("0.35")
PUBLISHED_TALK = re.compile(
    r"\b(published|market\s+(?:size|value|report|research)|implied\s+by|cross-?check\w*|"
    r"back-?solv\w*|calibrat\w*|consistent\s+with\s+(?:the\s+)?(?:provided|reported|stated))",
    re.IGNORECASE,
)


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
    """Compact rows (id, label, value, unit, period, tier, category) for the facts that matter
    to the missing assumptions only: the official facts their methods use, and the web evidence.
    Published market sizes and growth rates are left out: another method's answer is not
    evidence for a share (the scope_adjustment slot itself names its figure)."""
    refs = {r["id"]: r for r in state.get("facts", []) if r["category"] != MARKET_SIZE}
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
        category = refs[str(f.pk)]["category"]
        row = {
            "id": str(f.pk),
            "label": f.label[:120],
            "value": str(f.value.normalize()),
            "unit": f.currency if f.unit == "money" and f.currency else f.unit,
            "period": f.period_label,
            "tier": f.tier,
        }
        if category == "official":
            official.append(row)
        else:
            evidence.append({**row, "category": category})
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


# What one buyer is, as an assumption's own words state it. A spend stated per household cannot
# be multiplied by a head count of persons (the pet-food overshoot), nor a per-person spend by
# households. Conservative: only explicit "per household"-style wording counts, and a rationale
# that shows the conversion (÷ household size, "per person") is accepted.
_BASIS_PATTERNS: dict[str, re.Pattern[str]] = {
    "households": re.compile(
        r"\bper[- ](?:household|family|families)\b|\b(?:each|every|average|typical)\s+"
        r"(?:household|family)\b|\bhousehold[- ](?:spend\w*|expenditure|consumption)\b",
        re.IGNORECASE,
    ),
    "persons": re.compile(
        r"\bper[- ](?:person|capita|head|individual|adult|inhabitant|resident)\b",
        re.IGNORECASE,
    ),
    "businesses": re.compile(
        r"\bper[- ](?:business|company|firm|establishment|enterprise|store|outlet|location)\b",
        re.IGNORECASE,
    ),
}
# A household figure converted to persons (a rationale that shows its working is accepted).
_PERSON_CONVERSION = re.compile(
    r"\bdivid\w*\s+by\b|÷|\b(?:persons|people|members|individuals|adults)\s+per\s+"
    r"(?:household|family)\b|\bhousehold\s+size\b",
    re.IGNORECASE,
)
_BASIS_UNIT = {"persons": "person", "households": "household", "businesses": "business"}


def _basis_conflict(proposal: AssumptionProposal, basis: str) -> str | None:
    """Reason when the assumption is stated on a different basis than the count it multiplies.
    The label decides when it names a basis; else the rationale, unless that also shows the
    conversion to the right basis."""
    for text in (proposal.label, proposal.rationale):
        stated = {b for b, rx in _BASIS_PATTERNS.items() if rx.search(text)}
        if basis == "persons" and _PERSON_CONVERSION.search(text):
            stated.add("persons")
        if not stated:
            continue
        if basis in stated:
            return None
        wrong = _BASIS_UNIT[sorted(stated)[0]]
        right = _BASIS_UNIT[basis]
        return (
            f"basis mismatch: this spend is multiplied by a count of {right.upper()}S but it is "
            f"stated per {wrong}; state the annual spend per {right} (a household figure must be "
            "divided by the average household size)"
        )
    return None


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
    basis = slot.get("buyer_basis")
    if basis and slot["unit"] == "money":
        return _basis_conflict(proposal, basis)
    return None


UNANCHORED_MIN_SPREAD = Decimal(3)  # high / low of an assumption no independent fact supports


def _round_sig(value: Decimal, figures: int = 3) -> Decimal:
    """Three significant figures: a widened bound is a judgement, not 51.9615."""
    if value == 0:
        return value
    return value.quantize(Decimal(1).scaleb(value.adjusted() - figures + 1))


def widen_unanchored(
    p: AssumptionProposal, slot: dict[str, Any] | None, anchored: bool
) -> AssumptionProposal:
    """An assumption with no independent supporting fact is a guess: its range must say so.
    When high / low is under 3×, low and high are moved out symmetrically (in ratio) around the
    base, within the slot's bounds, and the rationale records it. Shares are not widened past
    0-100 or the slot's own bounds."""
    if anchored or p.low <= 0 or p.high / p.low >= UNANCHORED_MIN_SPREAD:
        return p
    factor = UNANCHORED_MIN_SPREAD.sqrt()
    low, high = min(p.low, p.base / factor), max(p.high, p.base * factor)
    if p.unit == "percent":
        ceiling = Decimal((slot or {}).get("max_percent") or 100)
        floor = Decimal((slot or {}).get("min_percent") or 0)
        high = max(p.high, min(high, ceiling))
        low = min(p.low, max(low, floor))
    note = (
        f" Range widened (to at least {UNANCHORED_MIN_SPREAD.normalize():f}× from low to high) "
        "because no gathered fact supports it."
    )
    return p.model_copy(
        update={
            "low": _round_sig(low),
            "high": _round_sig(high),
            "rationale": (p.rationale + note)[:2000],
        }
    )


UNANCHORED_PREFIX = "Unanchored prior: "


def mark_unanchored(p: AssumptionProposal) -> AssumptionProposal:
    """Say in the rationale (what the user reads and the grade is explained from) that the
    number is a prior with no independent fact behind it."""
    if p.rationale.lower().startswith(UNANCHORED_PREFIX.lower().strip()):
        return p
    return p.model_copy(update={"rationale": (UNANCHORED_PREFIX + p.rationale)[:2000]})


class _Anchors:
    """Which cited facts are independent support for which assumption key.

    Not independent: facts of a published market size (another method's answer; the
    scope_adjustment slot may cite them as the thing whose scope it judges, but never the very
    figure it multiplies) and the official value(s) the slot multiplies (the base, not evidence
    for the share applied to it)."""

    def __init__(self, state: AgentState, drafts: list[dict[str, Any]]) -> None:
        self.run_ids = {r["id"] for r in state.get("facts", [])}
        self.market_size = {r["id"] for r in state.get("facts", []) if r["category"] == MARKET_SIZE}
        self.multiplied: dict[str, set[str]] = {}
        self.roles: dict[str, set[str]] = {}
        for d in drafts:
            ids = {fid for fids in d["facts"].values() for fid in fids}
            for s in d["slots"]:
                self.multiplied.setdefault(s["key"], set()).update(ids)
                self.roles.setdefault(s["key"], set()).add(s["role"])

    def split(self, p: AssumptionProposal) -> tuple[list[str], list[str], list[str]]:
        """(independent ids, ids not independent, ids not gathered in this run)."""
        independent: list[str] = []
        not_independent: list[str] = []
        unknown: list[str] = []
        about_published = "scope_adjustment" in self.roles.get(p.key, set())
        for fid in p.supporting_fact_ids:
            if fid not in self.run_ids:
                unknown.append(fid)
            elif fid in self.multiplied.get(p.key, set()) or (
                fid in self.market_size and not about_published
            ):
                not_independent.append(fid)
            else:
                independent.append(fid)
        return independent, not_independent, unknown


# --- circularity -------------------------------------------------------------------------------


class _Evaluator:
    """The result a method would give with the proposed values, from its draft."""

    def __init__(self, drafts: list[dict[str, Any]], currency: str) -> None:
        self.currency = currency
        ids: set[str] = set()
        for d in drafts:
            ids |= {fid for fids in d["facts"].values() for fid in fids}
            ids |= {e["rate"]["fact"] for e in d.get("fx") or []}
        self.facts = {str(f.pk): f for f in Fact.objects.filter(pk__in=ids)}

    def amount(self, fact_id: str, draft: dict[str, Any]) -> Decimal | None:
        fact = self.facts.get(fact_id)
        if fact is None:
            return None
        value = Decimal(fact.value)
        if fact.unit != "money":
            return value
        current = fact.currency
        for _ in range(3):
            if current == self.currency:
                return value
            leg = next((e for e in draft.get("fx") or [] if e["from"] == current), None)
            rate_fact = self.facts.get(leg["rate"]["fact"]) if leg else None
            if leg is None or rate_fact is None or not rate_fact.value:
                return None
            rate = Decimal(rate_fact.value)
            value = value / rate if leg.get("invert") else value * rate
            current = leg["to"]
        return value if current == self.currency else None

    def implied(self, draft: dict[str, Any], values: dict[str, Range]) -> Range | None:
        try:
            formula = get_formula(draft["formula_id"])
        except KeyError:
            return None
        inputs: dict[str, list[Range]] = {}
        for role, fids in draft["facts"].items():
            amounts = [self.amount(fid, draft) for fid in fids]
            if any(a is None for a in amounts):
                return None
            inputs[role] = [Range.point(a) for a in amounts if a is not None]
        for slot in draft["slots"]:
            if slot["key"] in values:
                inputs.setdefault(slot["role"], []).append(values[slot["key"]])
            elif slot["required"]:
                return None
        try:
            return formula.fn(inputs)
        except (KeyError, ValueError, ArithmeticError):
            return None

    def published(self, draft: dict[str, Any], values: dict[str, Range]) -> list[Decimal]:
        """The published figure of this draft's geography as published (and scaled by the
        scope share when that is known): what a back-solved value would reproduce."""
        amounts = [self.amount(f, draft) for f in draft["facts"].get("published_value", [])]
        if not amounts or any(a is None for a in amounts):
            return []
        raw = sum((a for a in amounts if a is not None), Decimal(0))
        out = [raw]
        for slot in draft["slots"]:
            if slot["role"] == "scope_adjustment" and slot["key"] in values:
                out.append(raw * values[slot["key"]].base / 100)
        return [r for r in out if r > 0]


def _money(value: Decimal, currency: str) -> str:
    return f"{currency} {value:,.0f}"


def find_circular(
    accepted: dict[str, AssumptionProposal],
    existing: dict[str, Assumption],
    drafts: list[dict[str, Any]],
    anchors: _Anchors,
    currency: str,
) -> tuple[dict[str, str], dict[str, str]]:
    """(key → reason it is circular, key → note for a value kept near the published figure).

    A method other than the published one is circular when the result its proposed values give
    is within CIRCULAR_TOLERANCE of the published figure and a proposed value has nothing
    independent behind it, or when the model says it derived a value from the published figure
    (derived_from_published), or when its rationale talks about the published figure and the
    result is within CIRCULAR_TEXT_TOLERANCE of it. Values with independent facts that land
    near the figure by coincidence are kept, with a note."""
    values = {k: Range.of(a.value_low, a.value_base, a.value_high) for k, a in existing.items()}
    values.update({k: Range.of(p.low, p.base, p.high) for k, p in accepted.items()})
    evaluator = _Evaluator(drafts, currency)
    refs = {
        d["geography"]: evaluator.published(d, values) for d in drafts if d["method"] == "published"
    }
    circular: dict[str, str] = {}
    near: dict[str, str] = {}
    for d in drafts:
        if d["method"] == "published":
            continue
        keys = [s["key"] for s in d["slots"] if s["key"] in accepted]
        if not keys:
            continue
        for key in keys:
            if accepted[key].derived_from_published:
                circular[key] = (
                    "circular: you said this value was derived from a published market figure; "
                    "propose it from independent facts or as an unanchored prior"
                )
        result = evaluator.implied(d, values)
        candidates = refs.get(d["geography"]) or []
        if result is None or result.base <= 0 or not candidates:
            continue
        ref = min(candidates, key=lambda c: abs(result.base / c - 1))
        gap = abs(result.base / ref - 1)
        where = (
            f"the {d['method'].replace('_', '-')} result these values give "
            f"({_money(result.base, currency)}) is within {gap:.0%} of the published market "
            f"figure ({_money(ref, currency)})"
        )
        for key in keys:
            p = accepted[key]
            independent = bool(anchors.split(p)[0])
            if key in circular:
                continue
            if gap <= CIRCULAR_TOLERANCE and not independent:
                circular[key] = (
                    f"circular: {where} and no independent fact supports this value; a "
                    "share, spend or adoption rate must not be back-solved from a published "
                    "figure. Propose it from independent facts (prices, adoption counts, "
                    "per-capita spend) or as an unanchored prior without reference to any "
                    "market-size figure"
                )
            elif gap <= CIRCULAR_TEXT_TOLERANCE and PUBLISHED_TALK.search(p.rationale):
                circular[key] = (
                    f"circular: your rationale refers to a published or implied market figure "
                    f"and {where}. Do not choose or check values against published market "
                    "figures; use independent facts or an unanchored prior"
                )
            elif gap <= CIRCULAR_TOLERANCE:
                near[key] = f" Note: {where}; kept because an independent fact supports this value."
    return circular, {k: v for k, v in near.items() if k not in circular}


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
        stages=(estimate.spec or {}).get("seller_stages") or {},
    )
    slots = {**selection.slots, **_sam_som_slots(spec)}
    existing = {a.key: a for a in estimate.assumptions.all()}
    wanted = {k: s for k, s in slots.items() if k not in existing}
    anchors = _Anchors(state, selection.drafts)
    rejected: list[dict[str, str]] = []
    circular_log: list[dict[str, str]] = []
    near_published: dict[str, str] = {}
    retried: list[str] = []
    dropped_ids: list[str] = []
    note = None
    accepted: dict[str, AssumptionProposal] = {}

    def vet(attempt: int) -> None:
        """Move circular proposals out of `accepted` into `rejected` (asked again once)."""
        found, near = find_circular(accepted, existing, selection.drafts, anchors, spec.currency)
        near_published.update(near)
        for key, reason in found.items():
            accepted.pop(key, None)
            rejected.append({"key": key, "reason": reason, "attempt": str(attempt)})
            circular_log.append({"key": key, "reason": reason, "attempt": str(attempt)})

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
            vet(attempt=1)
            # Requested slots whose proposal was invalid (e.g. a share above its bound, or
            # one back-solved from a published figure) are asked once more with the reasons;
            # still invalid, they stay missing and calculate drops the method that needs them.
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
                    vet(attempt=2)
                except LLMError:
                    note = "retry of rejected proposals failed"
    created: list[str] = []
    unanchored: list[str] = []
    with transaction.atomic():
        for p in accepted.values():
            ids, not_independent, unknown = anchors.split(p)
            dropped_ids += unknown
            p = widen_unanchored(p, slots.get(p.key), bool(ids))
            if not ids:
                p = mark_unanchored(p)
                unanchored.append(p.key)
            extra = near_published.get(p.key, "")
            if not_independent:
                extra += (
                    f" {len(not_independent)} cited fact(s) not counted as support: they are "
                    "the value this assumption multiplies or a published market figure."
                )
            if extra:
                p = p.model_copy(update={"rationale": (p.rationale + extra)[:2000]})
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
    circular_dropped = sorted({c["key"] for c in circular_log if c["key"] in missing})
    return StepOutput(
        update={"selection": selection.drafts, "assumption_keys": sorted(existing)},
        detail={
            "prompt_id": PROMPT_ID,
            "created": created,
            "unanchored": sorted(unanchored),
            "rejected": rejected,
            "retried": retried,
            "missing": missing,
            "circular": circular_log,
            "circular_dropped": circular_dropped,
            "near_published": sorted(near_published),
            "dropped_fact_ids": len(dropped_ids),
            "selection_notes": selection.notes
            + [
                f"{k}: still circular after a second ask; the method that needs it is dropped"
                for k in circular_dropped
            ],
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
