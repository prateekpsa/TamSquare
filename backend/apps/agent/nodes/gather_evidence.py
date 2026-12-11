"""Node 6: web evidence (prices, adoption rates, published market sizes).

apps.evidence.pipeline.gather_evidence returns only validated ledger facts (tier C or D, with
quote and page snapshot). One call per evidence category keeps each fact attributed to what it
was searched for; geographies share a category's page budget.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings

from apps.agent.llm.schemas import MarketSpec
from apps.agent.nodes import deps
from apps.agent.nodes.common import StepOutput, check_cancelled, market_spec
from apps.agent.state import AgentState, FactRef
from apps.estimates.models import Estimate
from core.logging import get_logger

log = get_logger(__name__)

PRICE = "price"
ADOPTION = "adoption"
MARKET_SIZE = "market_size"


def _buyer(spec: MarketSpec) -> str:
    if spec.buyer_description:
        return spec.buyer_description
    return {"b2b": "businesses", "b2c": "consumers", "b2g": "government buyers"}[spec.buyer_type]


def requests_for(spec: MarketSpec) -> dict[str, list[dict[str, Any]]]:
    buyer = _buyer(spec)
    topics = {
        PRICE: (f"annual price or spend per buyer for {spec.product} ({buyer})", ("price",)),
        ADOPTION: (
            f"share of {buyer} that use or buy {spec.product}",
            ("adoption_rate", "share"),
        ),
        # Also the report's stated growth rate: a size for another year than the target is
        # brought to the target year with it (calc/formulas/growth.py).
        MARKET_SIZE: (
            f"market size of {spec.product}, base year and forecast, with CAGR",
            ("market_size", "growth_rate"),
        ),
    }
    return {
        category: [
            {
                "topic": topic[:300],
                "figure_types": figure_types,
                "geography": geography,
                "year": spec.target_year,
            }
            for geography in spec.geographies
        ]
        for category, (topic, figure_types) in topics.items()
    }


def run(estimate: Estimate, state: AgentState) -> StepOutput:
    spec = market_spec(state)
    facts: list[FactRef] = [f for f in state.get("facts", []) if f["category"] == "official"]
    if not getattr(settings, "AGENT_EVIDENCE_ENABLED", True):
        return StepOutput(update={"facts": facts}, detail={"skipped": "evidence disabled"})
    pages = int(getattr(settings, "AGENT_EVIDENCE_PAGES_PER_CATEGORY", 3))
    seen = {f["id"] for f in facts}
    counts: dict[str, int] = {}
    failures: list[dict[str, str]] = []
    for category, requests in requests_for(spec).items():
        check_cancelled(estimate)
        try:
            found = deps.gather_evidence(estimate=estimate, requests=requests, max_pages=pages)
        except Exception as exc:
            log.warning("agent_evidence_failed", category=category, error=type(exc).__name__)
            failures.append({"category": category, "error": type(exc).__name__})
            continue
        counts[category] = 0
        for fact in found:
            if str(fact.pk) in seen:
                continue
            seen.add(str(fact.pk))
            counts[category] += 1
            facts.append(
                FactRef(
                    id=str(fact.pk),
                    geography=fact.geography or "",
                    category=category,
                    source=fact.source.slug,
                    code=None,
                )
            )
    return StepOutput(
        update={"facts": facts},
        detail={"facts": counts, "pages_per_category": pages, "failures": failures},
    )
