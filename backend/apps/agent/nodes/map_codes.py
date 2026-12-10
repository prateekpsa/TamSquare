"""Node 2: propose industry codes per geography.

Candidates come only from the taxonomy search (pgvector, keyword fallback) in the system that
suits the geography. The LLM (map_codes.v1) ranks among those candidates; any code it returns
that is not a candidate is rejected and recorded in the step detail.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import transaction

from apps.agent.llm.gateway import LLMError
from apps.agent.llm.schemas import CodeChoice, CodeRanking, MarketSpec
from apps.agent.nodes.common import StepOutput, llm, market_spec, untrusted_market
from apps.agent.state import AgentState, MappingState
from apps.estimates.models import CodeMapping, Estimate, EstimateStatus, ProposedBy
from apps.taxonomy.models import IndustryCode
from apps.taxonomy.services import CodeMatch, search_codes

PROMPT_ID = "map_codes.v1"

EU_COUNTRIES = frozenset(
    {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "EL", "HU",
     "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"}
)  # fmt: skip
SYSTEM_BY_COUNTRY = {"US": "naics_2022", "IN": "nic_2008", "GB": "uk_sic_2007", "UK": "uk_sic_2007"}


def system_for(geography: str) -> str:
    country = geography.split("-")[0]
    if country in SYSTEM_BY_COUNTRY:
        return SYSTEM_BY_COUNTRY[country]
    if country in EU_COUNTRIES or country == "EU":
        return "nace_r2_1"
    return "isic_r4"


def overlaps(a: str, b: str) -> bool:
    """True when one code is the other or an ancestor of it (codes nest by prefix)."""
    return a.startswith(b) or b.startswith(a)


def most_specific(codes: list[str]) -> set[str]:
    """Codes with no descendant in the list: of a parent/child pair only the child is kept,
    so the same activity is never counted twice."""
    unique = set(codes)
    return {c for c in unique if not any(o != c and o.startswith(c) for o in unique)}


def candidates(spec: MarketSpec, system: str) -> list[CodeMatch]:
    """Best match per code across the spec's search phrases, highest score first."""
    limit = int(getattr(settings, "AGENT_CODE_CANDIDATES", 12))
    phrases = [*spec.search_terms, spec.product, spec.buyer_description]
    best: dict[str, CodeMatch] = {}
    for phrase in dict.fromkeys(p.strip() for p in phrases if p and p.strip()):
        for match in search_codes(phrase, system=system, limit=limit):
            current = best.get(match.code.code)
            if current is None or match.score > current.score:
                best[match.code.code] = match
    ranked = sorted(best.values(), key=lambda m: (-m.score, m.code.code))
    return ranked[:limit]


def _rank(
    estimate: Estimate,
    spec: MarketSpec,
    geography: str,
    system: str,
    found: list[CodeMatch],
) -> tuple[list[CodeChoice], list[dict[str, str]], str | None]:
    """LLM choices restricted to the candidates; returns (accepted, rejected, error)."""
    by_code = {m.code.code: m for m in found}
    try:
        reply = llm(
            estimate,
            PROMPT_ID,
            {
                "geography": geography,
                "system": system,
                "candidates": [
                    {"code": m.code.code, "title": m.code.title, "score": str(m.score)}
                    for m in found
                ],
                "untrusted_question": estimate.question,
                "untrusted_market": untrusted_market(spec),
            },
            CodeRanking,
        )
    except LLMError:
        reply = None
        error: str | None = "language model unavailable; used the top search match"
    else:
        error = None
    accepted: list[CodeChoice] = []
    rejected: list[dict[str, str]] = []
    for choice in reply.choices if reply else []:
        if choice.system != system or choice.code not in by_code:
            rejected.append({"system": choice.system, "code": choice.code})
        elif all(c.code != choice.code for c in accepted):
            accepted.append(choice)
    keep = most_specific([c.code for c in accepted])
    for choice in accepted:
        if choice.code not in keep:
            rejected.append(
                {"system": choice.system, "code": choice.code, "reason": "ancestor of a kept code"}
            )
    accepted = [c for c in accepted if c.code in keep]
    if not accepted and found:
        top = found[0]
        accepted.append(
            CodeChoice(
                system=system,
                code=top.code.code,
                confidence=min(top.score, Decimal(1)),
                is_niche=True,
                reason="Top search match (no valid ranking from the model).",
            )
        )
    return accepted, rejected, error


def run(estimate: Estimate, state: AgentState) -> StepOutput:
    spec = market_spec(state)
    proposals: list[tuple[str, IndustryCode, CodeChoice]] = []
    detail: dict[str, Any] = {"prompt_id": PROMPT_ID, "geographies": {}}
    cache: dict[str, list[CodeMatch]] = {}
    for geography in spec.geographies:
        system = system_for(geography)
        if system not in cache:
            cache[system] = candidates(spec, system)
        found = cache[system]
        accepted, rejected, error = _rank(estimate, spec, geography, system, found)
        codes = {m.code.code: m.code for m in found}
        proposals.extend((geography, codes[c.code], c) for c in accepted)
        detail["geographies"][geography] = {
            "system": system,
            "candidates": len(found),
            "proposed": [c.code for c in accepted],
            "rejected": rejected,
            **({"note": error} if error else {}),
        }
    mappings = _store(estimate, proposals)
    return StepOutput(
        update={"mappings": mappings},
        detail={**detail, "mappings": len(mappings)},
        status_after=EstimateStatus.AWAITING_CONFIRMATION,
        events=[
            (
                "codes_proposed",
                {"mappings_url": f"/api/v1/estimates/{estimate.pk}/code-mappings"},
            )
        ],
    )


@transaction.atomic
def _store(
    estimate: Estimate, proposals: list[tuple[str, IndustryCode, CodeChoice]]
) -> list[MappingState]:
    # A retried step replaces its own unconfirmed proposals.
    CodeMapping.objects.filter(
        estimate=estimate, proposed_by=ProposedBy.AGENT, confirmed=False
    ).delete()
    out: list[MappingState] = []
    for geography, code, choice in proposals:
        confidence = min(max(choice.confidence, Decimal(0)), Decimal(1)).quantize(Decimal("0.001"))
        row, _ = CodeMapping.objects.get_or_create(
            estimate=estimate,
            industry_code=code,
            geography=geography,
            defaults={
                "confidence": confidence,
                "proposed_by": ProposedBy.AGENT,
                "is_niche": choice.is_niche,
            },
        )
        out.append(mapping_state(row))
    return out


def mapping_state(row: CodeMapping) -> MappingState:
    return MappingState(
        id=str(row.pk),
        geography=row.geography,
        system=row.industry_code.system.slug,
        code=row.industry_code.code,
        title=row.industry_code.title,
        confidence=str(row.confidence),
        is_niche=row.is_niche,
    )
