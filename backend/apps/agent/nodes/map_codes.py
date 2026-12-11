"""Node 2: propose industry codes per geography.

Candidates come only from the taxonomy search (pgvector, keyword fallback) in the system that
suits the geography, searched twice: once for the industry of the BUYERS and once for the
industry that makes, sells or installs the PRODUCT. The LLM (map_codes.v3) gives each code a
role and, for sellers, a value-chain stage (producer, distributor, retailer, service);
a code that is not a candidate of that role is rejected and recorded in the step detail.
For a business market the role sets the stored flag (buyer: is_niche false, seller: true),
which binding reads as "buyer industry" / "seller industry".
"""

from __future__ import annotations

from dataclasses import dataclass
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

PROMPT_ID = "map_codes.v3"
GUARANTEED_PER_PHRASE = 3
PRINCIPAL_KEY = "principal_codes"  # Estimate.spec key: ["<geography>:<seller code>", ...]
STAGES_KEY = "seller_stages"  # Estimate.spec key: {"<geography>:<seller code>": stage}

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


def principal_key(geography: str, code: str) -> str:
    return f"{geography}:{code}"


def overlaps(a: str, b: str) -> bool:
    """True when one code is the other or an ancestor of it (codes nest by prefix)."""
    return a.startswith(b) or b.startswith(a)


def most_specific(codes: list[str]) -> set[str]:
    """Codes with no descendant in the list: of a parent/child pair only the child is kept,
    so the same activity is never counted twice."""
    unique = set(codes)
    return {c for c in unique if not any(o != c and o.startswith(c) for o in unique)}


@dataclass(frozen=True)
class Candidates:
    """Taxonomy matches kept apart by role so the model cannot pick a seller-industry code as
    the buyer industry just because it matched the product text."""

    buyer: list[CodeMatch]
    seller: list[CodeMatch]

    def pool(self, role: str) -> list[CodeMatch]:
        return self.buyer if role == "buyer" else self.seller

    def all(self) -> dict[str, CodeMatch]:
        return {m.code.code: m for m in [*self.seller, *self.buyer]}


def role_phrases(spec: MarketSpec) -> tuple[list[str], list[str]]:
    """(buyer phrases, seller phrases). Search terms are prefixed "buyer:" or "seller:"; an
    unprefixed term counts for both. Consumers are not an industry, so a consumer market has
    no buyer phrases."""
    buyer: list[str] = []
    seller: list[str] = []
    for term in spec.search_terms:
        head, _, rest = term.partition(":")
        label = head.strip().lower()
        if label in ("buyer", "seller") and rest.strip():
            (buyer if label == "buyer" else seller).append(rest)
        else:
            buyer.append(term)
            seller.append(term)
    buyer.append(spec.buyer_description)
    seller.append(spec.product)
    clean = [
        list(dict.fromkeys(p.strip() for p in phrases if p and p.strip()))
        for phrases in (buyer, seller)
    ]
    return ([] if spec.buyer_type == "b2c" else clean[0]), clean[1]


def _search(phrases: list[str], system: str, limit: int) -> list[CodeMatch]:
    """Best match per code across the phrases. Every phrase keeps its own top matches, so a
    phrase with strong but generic matches cannot crowd out the one code a more precise
    phrase found; the rest of the list is filled by score."""
    per_phrase = [search_codes(phrase, system=system, limit=limit) for phrase in phrases]
    best: dict[str, CodeMatch] = {}
    for matches in per_phrase:
        for match in matches:
            current = best.get(match.code.code)
            if current is None or match.score > current.score:
                best[match.code.code] = match
    keep = {m.code.code for matches in per_phrase for m in matches[:GUARANTEED_PER_PHRASE]}
    ranked = sorted(best.values(), key=lambda m: (-m.score, m.code.code))
    chosen = [m for m in ranked if m.code.code in keep][:limit]
    chosen += [m for m in ranked if m.code.code not in {c.code.code for c in chosen}][
        : limit - len(chosen)
    ]
    return sorted(chosen, key=lambda m: (-m.score, m.code.code))


def candidates(spec: MarketSpec, system: str) -> Candidates:
    limit = int(getattr(settings, "AGENT_CODE_CANDIDATES", 12))
    buyer_phrases, seller_phrases = role_phrases(spec)
    return Candidates(
        buyer=_search(buyer_phrases, system, limit), seller=_search(seller_phrases, system, limit)
    )


def _stored_niche(spec: MarketSpec, choice: CodeChoice, role: str) -> bool:
    """Business markets: the buyer industry matches the market (false), the seller industry is
    broader than it (true); binding reads the two roles from this flag. Consumer markets keep
    the model's own judgement of whether the code is broader than the market."""
    if spec.buyer_type == "b2c":
        return choice.is_niche
    return role == "seller"


def _rank(
    estimate: Estimate,
    spec: MarketSpec,
    geography: str,
    system: str,
    found: Candidates,
) -> tuple[list[CodeChoice], list[dict[str, str]], str | None]:
    """LLM choices restricted to the candidates of their role; returns (accepted, rejected,
    error). Accepted choices carry their final role and is_niche flag."""

    def listing(matches: list[CodeMatch]) -> list[dict[str, str]]:
        return [
            {"code": m.code.code, "title": m.code.title, "score": str(m.score)} for m in matches
        ]

    try:
        reply = llm(
            estimate,
            PROMPT_ID,
            {
                "geography": geography,
                "system": system,
                "buyer_type": spec.buyer_type,
                "buyer_candidates": listing(found.buyer),
                "seller_candidates": listing(found.seller),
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
        role = choice.role or ("seller" if choice.is_niche else "buyer")
        if role == "buyer" and reply and not reply.buyers_defined_by_industry:
            rejected.append(
                {
                    "system": choice.system,
                    "code": choice.code,
                    "role": role,
                    "reason": "buyers are not defined by an industry",
                }
            )
            continue
        in_role = {m.code.code for m in found.pool(role)}
        if choice.system != system or choice.code not in in_role:
            # Not a candidate, or a candidate only of the other role (e.g. a software
            # publisher offered as the buyer industry).
            rejected.append({"system": choice.system, "code": choice.code, "role": role})
        elif all(c.code != choice.code for c in accepted):
            accepted.append(
                choice.model_copy(
                    update={
                        "role": role,
                        "is_niche": _stored_niche(spec, choice, role),
                        # A stage only describes a seller code.
                        "stage": choice.stage if role == "seller" else None,
                    }
                )
            )
    kept: set[tuple[str, str]] = set()
    for role in ("buyer", "seller"):
        kept |= {(role, c) for c in most_specific([c.code for c in accepted if c.role == role])}
    for choice in accepted:
        if (choice.role or "", choice.code) not in kept:
            rejected.append(
                {"system": choice.system, "code": choice.code, "reason": "ancestor of a kept code"}
            )
    accepted = [c for c in accepted if (c.role or "", c.code) in kept]
    if not accepted and (found.seller or found.buyer):
        top = (found.seller or found.buyer)[0]
        accepted.append(
            CodeChoice(
                system=system,
                code=top.code.code,
                confidence=min(top.score, Decimal(1)),
                role="seller",
                is_niche=True,
                reason="Top search match (no valid ranking from the model).",
            )
        )
    return accepted, rejected, error


def run(estimate: Estimate, state: AgentState) -> StepOutput:
    spec = market_spec(state)
    proposals: list[tuple[str, IndustryCode, CodeChoice]] = []
    detail: dict[str, Any] = {"prompt_id": PROMPT_ID, "geographies": {}}
    cache: dict[str, Candidates] = {}
    principal: list[str] = []
    stages: dict[str, str] = {}
    for geography in spec.geographies:
        system = system_for(geography)
        if system not in cache:
            cache[system] = candidates(spec, system)
        found = cache[system]
        accepted, rejected, error = _rank(estimate, spec, geography, system, found)
        codes = {m.code.code: m.code for m in [*found.buyer, *found.seller]}
        proposals.extend((geography, codes[c.code], c) for c in accepted)
        principal += [
            principal_key(geography, c.code)
            for c in accepted
            if c.role == "seller" and c.principal_output
        ]
        stages |= {
            principal_key(geography, c.code): c.stage
            for c in accepted
            if c.role == "seller" and c.stage
        }
        detail["geographies"][geography] = {
            "system": system,
            "candidates": {"buyer": len(found.buyer), "seller": len(found.seller)},
            "proposed": [c.code for c in accepted],
            "roles": {c.code: c.role for c in accepted},
            "stages": {c.code: c.stage for c in accepted if c.role == "seller" and c.stage},
            "rejected": rejected,
            **({"note": error} if error else {}),
        }
    mappings = _store(estimate, proposals)
    # Which seller codes are the product's own industry (read by binding for the share bounds).
    # Kept on the estimate, outside the user-editable MarketSpec fields.
    # Which value-chain stage each seller code is (read by binding: one stage per product).
    estimate.spec = {**(estimate.spec or {}), PRINCIPAL_KEY: principal, STAGES_KEY: stages}
    estimate.save(update_fields=["spec", "updated_at"])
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
