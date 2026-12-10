"""World Bank Indicators API: GDP, population and similar country-level series (no key)."""

from __future__ import annotations

import json
from decimal import Decimal

from apps.sources.connectors.base import (
    BaseConnector,
    FactDraft,
    RawResponse,
    SeriesQuery,
    SeriesRef,
    annual_period,
    json_pointer,
)

API_ROOT = "https://api.worldbank.org/v2"

# measure name → (indicator, label, unit, currency)
INDICATORS: dict[str, tuple[str, str, str, str | None]] = {
    "gdp": ("NY.GDP.MKTP.CD", "GDP (current US$)", "money", "USD"),
    "gdp_per_capita": ("NY.GDP.PCAP.CD", "GDP per capita (current US$)", "money", "USD"),
    "population": ("SP.POP.TOTL", "Population, total", "persons", None),
    "household_consumption": (
        "NE.CON.PRVT.CD",
        "Households final consumption expenditure (current US$)",
        "money",
        "USD",
    ),
}


class WorldBankConnector(BaseConnector):
    slug = "world_bank"

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        geo = query.geography
        if len(geo) != 2 and geo != "WLD":
            return []  # national level only
        country = "WLD" if geo == "WLD" else geo
        refs = []
        for measure in query.measures or ("gdp", "population"):
            if measure not in INDICATORS:
                continue
            indicator, label, *_ = INDICATORS[measure]
            date_param = ("date", str(query.year)) if query.year else ("mrnev", "1")
            refs.append(
                SeriesRef(
                    source_slug=self.slug,
                    dataset_external_id=f"WDI/{indicator}",
                    dataset_title=f"World Development Indicators: {label}",
                    url=f"{API_ROOT}/country/{country}/indicator/{indicator}",
                    params=(("format", "json"), date_param, ("per_page", "100")),
                    geography=geo,
                    period_label=str(query.year) if query.year else "latest",
                    human_url=f"https://data.worldbank.org/indicator/{indicator}",
                    extra=(("measure", measure),),
                )
            )
        return refs

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        raw = self._get(ref)
        self._expect(raw, 200)
        return [raw]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        body = json.loads(raw.content, parse_float=Decimal)
        if not isinstance(body, list) or len(body) < 2 or not body[1]:
            return []
        _, label, unit, currency = INDICATORS[raw.ref.extra_dict()["measure"]]
        drafts = []
        for i, obs in enumerate(body[1]):
            if obs.get("value") is None:
                continue
            year = int(obs["date"])
            period, start, end = annual_period(year)
            drafts.append(
                FactDraft(
                    label=f"{label}, {obs['country']['value']}, {year}",
                    value=Decimal(str(obs["value"])),
                    unit=unit,
                    currency=currency,
                    price_basis="nominal" if currency else None,
                    period_label=period,
                    period_start=start,
                    period_end=end,
                    geography=raw.ref.geography,
                    series_id=obs["indicator"]["id"],
                    extraction_path=json_pointer(1, i, "value"),
                    source_url=raw.ref.human_url,
                )
            )
        return drafts
