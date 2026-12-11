"""Node 5: official statistics for each confirmed code and geography.

Connectors are chosen by geography (only those present in the source registry); each query
goes through apps.sources.ingest.ingest, which snapshots the response and records ledger
facts. One failing source is recorded in the step detail and the step continues.
Official exchange rates (World Bank, local currency per USD) are fetched for the currencies
the estimate needs to convert (see fx_targets); binding turns them into plan fx entries.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings

from apps.agent.llm.schemas import MarketSpec
from apps.agent.nodes import deps
from apps.agent.nodes.binding import ALL_SECTORS_CODE
from apps.agent.nodes.common import StepOutput, check_cancelled, market_spec
from apps.agent.nodes.map_codes import EU_COUNTRIES
from apps.agent.state import AgentState, FactRef, MappingState
from apps.estimates.models import Estimate
from apps.ledger.models import Fact
from apps.sources.connectors.base import SeriesQuery
from apps.sources.connectors.world_bank import EXCHANGE_RATE, country_for_currency, currency_of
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
        out: list[tuple[SeriesQuery, str | None]] = []
        for m in mappings:
            code = IndustryCode.objects.filter(system__slug=m["system"], code=m["code"]).first()
            if code is None:
                continue
            for row in crosswalk(code, "hs_2022")[:3]:
                out.append((SeriesQuery(geography, "hs_2022", row.to_code.code), m["code"]))
        return out
    return [(SeriesQuery(geography, m["system"], m["code"]), m["code"]) for m in mappings]


def economy_wide_query(
    geography: str, spec: MarketSpec, mappings: list[MappingState], available: set[str]
) -> SeriesQuery | None:
    """Count of all businesses (CBP NAICS 00) when a business market has no buyer-industry
    code: its buyers span every industry (e.g. IT support for SMBs), so bottom_up counts all
    businesses rather than the sellers' establishments."""
    if spec.buyer_type == "b2c" or any(not m["is_niche"] for m in mappings):
        return None
    if country_of(geography) != "US" or "census_cbp" not in available:
        return None
    return SeriesQuery(geography, "naics_2022", ALL_SECTORS_CODE, year=spec.target_year)


def fx_targets(spec: MarketSpec) -> dict[str, str]:
    """Currency → country to query for its official rate (local currency per USD).

    Every geography's currency other than the estimate's, and the estimate currency itself
    when it is not USD (for USD facts, and for cross rates via USD)."""
    targets: dict[str, str] = {}
    wanted = [(currency_of(g), country_of(g)) for g in spec.geographies]
    if spec.currency != "USD":
        home = next((c for cur, c in wanted if cur == spec.currency), None)
        wanted.append((spec.currency, home or country_for_currency(spec.currency) or ""))
    for currency, country in wanted:
        if currency and currency != "USD" and country:
            targets.setdefault(currency, country)
    return targets


def _ingest(
    slug: str, query: SeriesQuery, geography: str, failures: list[dict[str, str]]
) -> list[Fact] | None:
    """Facts from one query, or None (failure recorded) when the source fails."""
    try:
        return deps.ingest_series(slug, query)
    except Exception as exc:
        log.warning("agent_source_failed", source=slug, error=type(exc).__name__)
        failures.append(
            {
                "source": slug,
                "geography": geography,
                "error": f"{type(exc).__name__}: {str(exc)[:200]}",
            }
        )
        return None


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
                found = _ingest(slug, query, geography, failures)
                if found is None:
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
        everyone = economy_wide_query(geography, spec, mappings, available)
        if everyone is not None:
            check_cancelled(estimate)
            for fact in _ingest("census_cbp", everyone, geography, failures) or []:
                if str(fact.pk) not in seen:
                    seen.add(str(fact.pk))
                    facts.append(
                        FactRef(
                            id=str(fact.pk),
                            geography=geography,
                            category="official",
                            source="census_cbp",
                            code=ALL_SECTORS_CODE,
                        )
                    )
    fx_rates: dict[str, str] = {}
    if "world_bank" in available:
        for currency, country in fx_targets(spec).items():
            check_cancelled(estimate)
            query = SeriesQuery(country, year=spec.target_year, measures=(EXCHANGE_RATE,))
            for fact in _ingest("world_bank", query, country, failures) or []:
                fx_rates[currency] = str(fact.pk)
                if str(fact.pk) not in seen:
                    seen.add(str(fact.pk))
                    facts.append(
                        FactRef(
                            id=str(fact.pk),
                            geography=country,
                            category="official",
                            source="world_bank",
                            code=None,
                        )
                    )
    detail: dict[str, Any] = {
        "sources": used,
        "facts": len(facts),
        "failures": failures,
        "fx_rates": fx_rates,
    }
    return StepOutput(update={"facts": facts}, detail=detail)
