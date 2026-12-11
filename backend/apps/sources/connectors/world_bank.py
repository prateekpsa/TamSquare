"""World Bank Indicators API: GDP, population and similar country-level series (no key).

The "exchange_rate" measure is the official rate PA.NUS.FCRF (local currency units per USD,
period average) as a "ratio" fact: one fact, the latest year with a value at or before the
requested year (or the latest available when no year is asked).
"""

from __future__ import annotations

import json
from decimal import Decimal

from apps.sources.connectors.base import (
    BaseConnector,
    CitationSubject,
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
    "exchange_rate": (
        "PA.NUS.FCRF",
        "Official exchange rate (LCU per US$, period average)",
        "ratio",
        None,
    ),
}
EXCHANGE_RATE = "exchange_rate"
FX_LOOKBACK_YEARS = 10

EURO_AREA = frozenset({
    "AT", "BE", "CY", "DE", "EE", "ES", "FI", "FR", "GR", "HR", "IE", "IT", "LT", "LU",
    "LV", "MT", "NL", "PT", "SI", "SK", "EU",
})  # fmt: skip
CURRENCIES: dict[str, str] = {
    "US": "USD", "IN": "INR", "GB": "GBP", "JP": "JPY", "CN": "CNY", "CA": "CAD",
    "AU": "AUD", "NZ": "NZD", "BR": "BRL", "MX": "MXN", "CH": "CHF", "SE": "SEK",
    "NO": "NOK", "DK": "DKK", "PL": "PLN", "SG": "SGD", "HK": "HKD", "ZA": "ZAR",
    "KR": "KRW", "AE": "AED", "SA": "SAR",
}  # fmt: skip


def currency_of(geography: str) -> str | None:
    """Local currency of a country (or sub-national geography such as US-CA), if known."""
    country = geography.split("-")[0].upper()
    country = "GB" if country == "UK" else country
    return "EUR" if country in EURO_AREA else CURRENCIES.get(country)


def country_for_currency(currency: str) -> str | None:
    """A country whose official rate gives this currency per USD (DE for EUR)."""
    if currency == "EUR":
        return "DE"
    return next((c for c, cur in CURRENCIES.items() if cur == currency), None)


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
            if measure == EXCHANGE_RATE:
                if currency_of(geo) is None:
                    continue
                if query.year:  # latest year with a value ≤ the requested year
                    date_param = ("date", f"{query.year - FX_LOOKBACK_YEARS}:{query.year}")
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
        measure = raw.ref.extra_dict()["measure"]
        _, label, unit, currency = INDICATORS[measure]
        rows = [(i, obs) for i, obs in enumerate(body[1]) if obs.get("value") is not None]
        if measure == EXCHANGE_RATE and rows:
            rows = [max(rows, key=lambda row: int(row[1]["date"]))]
        drafts = []
        for i, obs in rows:
            year = int(obs["date"])
            period, start, end = annual_period(year)
            text = f"{label}, {obs['country']['value']}, {year}"
            if measure == EXCHANGE_RATE:
                text = (
                    f"Official exchange rate, {obs['country']['value']}: "
                    f"{currency_of(raw.ref.geography)} per USD, period average, {year}"
                )
            drafts.append(
                FactDraft(
                    label=text,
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

    def citation_title(self, subject: CitationSubject) -> str:
        # World Bank style: "World Development Indicators: <indicator name> [<code>]".
        indicator = subject.dataset_id.removeprefix("WDI/")
        title = subject.dataset_title or "World Development Indicators"
        return f"{title} [{indicator}]" if indicator and indicator not in title else title

    def citation_details(self, subject: CitationSubject) -> list[str]:
        return [
            "World Bank Indicators API (v2)",
            f"country {subject.geography}",
            f"year {subject.period_label}",
        ]
