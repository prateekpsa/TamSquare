"""Node 5: official statistics for each confirmed code and geography.

Connectors are chosen by geography (only those present in the source registry); each query
goes through apps.sources.ingest.ingest, which snapshots the response and records ledger
facts. One failing source is recorded in the step detail and the step continues.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings

from apps.agent.llm.schemas import MarketSpec
from apps.agent.nodes import deps
from apps.agent.nodes.common import StepOutput, check_cancelled, market_spec
from apps.agent.nodes.map_codes import EU_COUNTRIES
from apps.agent.state import AgentState, FactRef, MappingState
from apps.estimates.models import Estimate
from apps.sources.connectors.base import SeriesQuery
from apps.taxonomy.models import IndustryCode
from apps.taxonomy.services import crosswalk
from core.logging import get_logger

log = get_logger(__name__)

COUNTRY_SOURCES: dict[str, tuple[str, ...]] = {
    "US": ("census_cbp", "census_econ", "census_nonemployer", "bea", "bls"),
    "IN": ("mospi", "data_gov_in"),
    "GB": ("companies_house",),
}
EU_SOURCES = ("eurostat",)
GLOBAL_INDUSTRY_SOURCES = ("oecd", "ilostat", "undata")
# Population and household series for consumer markets, in order of preference.
CONSUMER_SOURCES = ("world_bank", "data_commons")
WORLD_BANK_CONSUMER_MEASURES = ("population", "household_consumption")
TRADE_SOURCES = ("comtrade",)


def country_of(geography: str) -> str:
    country = geography.split("-")[0]
    return "GB" if country == "UK" else country


def sources_for(geography: str, spec: MarketSpec, *, trade: bool) -> list[str]:
    country = country_of(geography)
    slugs = list(COUNTRY_SOURCES.get(country, ()))
    if country in EU_COUNTRIES or country == "EU":
        slugs.extend(EU_SOURCES)
    slugs.extend(GLOBAL_INDUSTRY_SOURCES)
    if spec.buyer_type == "b2c":
        slugs.extend(CONSUMER_SOURCES)
    if trade:
        slugs.extend(TRADE_SOURCES)
    return slugs


def _queries(
    slug: str, geography: str, spec: MarketSpec, mappings: list[MappingState]
) -> list[tuple[SeriesQuery, str | None]]:
    """(query, mapped code it answers for) pairs for one source and geography."""
    if slug == "world_bank":
        return [(SeriesQuery(geography, measures=WORLD_BANK_CONSUMER_MEASURES), None)]
    if slug == "data_commons":
        return [(SeriesQuery(geography), None)]
    if slug in TRADE_SOURCES:
        out = []
        for m in mappings:
            code = IndustryCode.objects.filter(system__slug=m["system"], code=m["code"]).first()
            if code is None:
                continue
            for row in crosswalk(code, "hs_2022")[:3]:
                out.append((SeriesQuery(geography, "hs_2022", row.to_code.code), m["code"]))
        return out
    return [(SeriesQuery(geography, m["system"], m["code"]), m["code"]) for m in mappings]


def run(estimate: Estimate, state: AgentState) -> StepOutput:
    spec = market_spec(state)
    available = deps.available_connectors()
    trade = any(p["method"] == "trade_flow" for p in state.get("method_plan", []))
    per_geo = int(getattr(settings, "AGENT_MAX_CODES_PER_GEOGRAPHY", 3))
    facts: list[FactRef] = []
    seen: set[str] = set()
    used: list[str] = []
    failures: list[dict[str, str]] = []
    for geography in spec.geographies:
        mappings = [m for m in state.get("mappings", []) if m["geography"] == geography][:per_geo]
        consumer_found = False
        for slug in sources_for(geography, spec, trade=trade):
            if slug not in available:
                continue
            if slug == "data_commons" and consumer_found:
                continue  # world_bank already gave the consumer series
            for query, code in _queries(slug, geography, spec, mappings):
                check_cancelled(estimate)
                try:
                    found = deps.ingest_series(slug, query)
                except Exception as exc:
                    log.warning("agent_source_failed", source=slug, error=type(exc).__name__)
                    failures.append(
                        {
                            "source": slug,
                            "geography": geography,
                            "error": f"{type(exc).__name__}: {str(exc)[:200]}",
                        }
                    )
                    continue
                if found and slug not in used:
                    used.append(slug)
                consumer_found = consumer_found or (slug in CONSUMER_SOURCES and bool(found))
                for fact in found:
                    if str(fact.pk) in seen:
                        continue
                    seen.add(str(fact.pk))
                    facts.append(
                        FactRef(
                            id=str(fact.pk),
                            geography=geography,
                            category="official",
                            source=slug,
                            code=code,
                        )
                    )
    detail: dict[str, Any] = {"sources": used, "facts": len(facts), "failures": failures}
    return StepOutput(update={"facts": facts}, detail=detail)
