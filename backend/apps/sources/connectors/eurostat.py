"""Eurostat structural business statistics (SBS) by NACE Rev. 2 activity and country (no key).

Dataset `sbs_ovw_act` ("Enterprises by detailed NACE Rev. 2 activity and special aggregates",
reference years 2021 onwards) through the JSON-stat dissemination API. One request asks for
the class, group and division of the requested code; the finest level that has data is used.
Money is published in million euro and converted to euro in the fact (the label says so).

Eurostat geography codes are ISO 3166-1 alpha-2 except Greece (EL) and the United Kingdom
(UK); "EU" means the EU-27 aggregate (EU27_2020).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from apps.sources.connectors.base import FactDraft, RawResponse, SeriesQuery, SeriesRef
from apps.sources.connectors.sdmx_base import (
    SdmxConnector,
    activity_codes,
    activity_notation,
    is_requested_code,
    load_json,
    parse_jsonstat,
    pick_year,
    scale_label,
)

API_ROOT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
DATASET = "sbs_ovw_act"
DATASET_TITLE = "Structural business statistics: enterprises by NACE Rev. 2 activity"
HUMAN_URL = f"https://ec.europa.eu/eurostat/databrowser/view/{DATASET}/default/table"


@dataclass(frozen=True)
class Indicator:
    code: str
    label: str
    unit: str
    scale: Decimal = Decimal(1)
    currency: str | None = None
    source_unit: str = ""


# measure name → SBS indicator
INDICATORS: dict[str, Indicator] = {
    "enterprises": Indicator("ENT_NR", "Number of enterprises", "count"),
    "persons_employed": Indicator("EMP_NR", "Persons employed", "persons"),
    "employees": Indicator("SAL_NR", "Employees", "persons"),
    "turnover": Indicator(
        "NETTUR_MEUR", "Net turnover", "money", Decimal(10**6), "EUR", "million EUR"
    ),
    "value_added": Indicator(
        "AV_MEUR", "Value added at factor cost", "money", Decimal(10**6), "EUR", "million EUR"
    ),
}

# Our ISO alpha-2 → Eurostat geo code, where they differ.
_GEO_ALIASES = {"GR": "EL", "GB": "UK", "EU": "EU27_2020"}
# Countries SBS covers: EU-27, EFTA, and candidate / neighbouring countries that report.
COVERED = frozenset(
    [
        "AT",
        "BE",
        "BG",
        "HR",
        "CY",
        "CZ",
        "DK",
        "EE",
        "FI",
        "FR",
        "DE",
        "EL",
        "HU",
        "IE",
        "IT",
        "LV",
        "LT",
        "LU",
        "MT",
        "NL",
        "PL",
        "PT",
        "RO",
        "SK",
        "SI",
        "ES",
        "SE",
        "NO",
        "IS",
        "CH",
        "LI",
        "UK",
        "ME",
        "MK",
        "AL",
        "RS",
        "TR",
        "BA",
        "XK",
        "UA",
        "MD",
        "GE",
        "EU27_2020",
    ]
)


def eurostat_geo(geography: str) -> str | None:
    geo = _GEO_ALIASES.get(geography.upper(), geography.upper())
    return geo if geo in COVERED else None


class EurostatConnector(SdmxConnector):
    slug = "eurostat"

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        geo = eurostat_geo(query.geography)
        codes = activity_codes(query.industry_system, query.industry_code)
        if geo is None or not codes:
            return []
        measures = [m for m in (query.measures or tuple(INDICATORS)) if m in INDICATORS]
        if not measures:
            return []
        params: list[tuple[str, str]] = [("format", "JSON"), ("lang", "EN"), ("geo", geo)]
        params += [("nace_r2", c) for c in codes]
        params += [("indic_sbs", INDICATORS[m].code) for m in measures]
        if query.year:
            params += [
                ("sinceTimePeriod", str(query.year - 4)),
                ("untilTimePeriod", str(query.year)),
            ]
        else:
            params.append(("lastTimePeriod", "5"))
        return [
            SeriesRef(
                source_slug=self.slug,
                dataset_external_id=DATASET,
                dataset_title=DATASET_TITLE,
                url=f"{API_ROOT}/{DATASET}",
                params=tuple(params),
                geography=query.geography.upper(),
                period_label=str(query.year) if query.year else "latest",
                industry_system=query.industry_system,
                industry_code=query.industry_code,
                human_url=HUMAN_URL,
                extra=(
                    ("codes", tuple(codes)),
                    ("measures", tuple(measures)),
                    ("year", query.year),
                ),
            )
        ]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        observations = parse_jsonstat(load_json(raw.content))
        extra = raw.ref.extra_dict()
        requested = raw.ref.industry_code
        by_code = {ind.code: (name, ind) for name, ind in INDICATORS.items()}
        for code in extra["codes"]:  # finest level with data wins
            at_code = [o for o in observations if o.dims.get("nace_r2") == code]
            year = pick_year(at_code, extra["year"])
            if year is None:
                continue
            notation = activity_notation(code)
            exact = is_requested_code(requested, code)
            drafts = []
            for obs in at_code:
                if obs.year != year or obs.dims.get("indic_sbs") not in by_code:
                    continue
                name, ind = by_code[obs.dims["indic_sbs"]]
                source_unit = f" ({ind.source_unit} in source)" if ind.source_unit else ""
                drafts.append(
                    self.draft(
                        raw,
                        obs,
                        label=(
                            f"Eurostat SBS: {ind.label}, NACE Rev. 2 {notation} "
                            f"{obs.names.get('nace_r2', '')}, {obs.names.get('geo', '')}, "
                            f"{year}{source_unit}"
                        ),
                        unit=ind.unit,
                        scale=ind.scale,
                        currency=ind.currency,
                        series_id=f"{DATASET}:{ind.code}:{obs.dims.get('geo')}:{code}",
                        industry_system=raw.ref.industry_system if exact else None,
                        industry_code=requested if exact else None,
                        notes={
                            "classification": "NACE Rev. 2",
                            "activity": code,
                            "measure": name,
                            **({"fallback_from": requested} if not exact else {}),
                            **(
                                {"source_unit": f"{ind.source_unit} ({scale_label(ind.scale)})"}
                                if ind.source_unit
                                else {}
                            ),
                        },
                    )
                )
            if drafts:
                return drafts
        return []
