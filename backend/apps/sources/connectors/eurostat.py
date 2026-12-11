"""Eurostat structural business statistics (SBS) by NACE Rev. 2 activity and country (no key).

Dataset `sbs_ovw_act` ("Enterprises by detailed NACE Rev. 2 activity and special aggregates",
reference years 2021 onwards) through the JSON-stat dissemination API. One request asks for
the class, group and division of the requested code; the finest level that has data is used.
Money is published in million euro and converted to euro in the fact (the label says so).

Industry codes: the dataset is NACE Rev. 2. A NACE Rev. 2.1 code is translated through the
official correspondence (apps/taxonomy/nace.py) and every linked Rev. 2 activity is queried: one
fact per Rev. 2 code actually used, labelled with that code and the kind of correspondence
(a one-to-many or many-to-one link is "partial"; the caller's share assumption covers it).

Eurostat geography codes are ISO 3166-1 alpha-2 except Greece (EL) and the United Kingdom
(UK); "EU" means the EU-27 aggregate (EU27_2020).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from apps.sources.connectors.base import FactDraft, RawResponse, SeriesQuery, SeriesRef
from apps.sources.connectors.sdmx_base import (
    ActivityLink,
    SdmxConnector,
    activity_notation,
    activity_plan,
    is_requested_code,
    load_json,
    parse_jsonstat,
    pick_activities,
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
        if geo is None:
            return []
        plan = activity_plan(query.industry_system, query.industry_code, "nace_r2")
        if not plan.links:
            return []
        measures = [m for m in (query.measures or tuple(INDICATORS)) if m in INDICATORS]
        if not measures:
            return []
        codes = list(dict.fromkeys(c for link in plan.links for c in link.candidates))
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
                    # (Rev. 2 code, exact, SDMX candidates finest first) per linked activity
                    ("links", tuple((li.code, li.exact, li.candidates) for li in plan.links)),
                    ("translated", plan.translated),
                    ("requested", plan.requested),
                    ("measures", tuple(measures)),
                    ("year", query.year),
                ),
            )
        ]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        observations = parse_jsonstat(load_json(raw.content))
        extra = raw.ref.extra_dict()
        requested = raw.ref.industry_code
        translated = bool(extra.get("translated"))
        by_code = {ind.code: (name, ind) for name, ind in INDICATORS.items()}
        links = [ActivityLink(c, e, tuple(cand)) for c, e, cand in extra["links"]]
        picks = pick_activities(
            links,
            lambda code: [o for o in observations if o.dims.get("nace_r2") == code],
            extra["year"],
        )
        drafts = []
        for pick in picks:
            code = pick.sdmx_code
            notation = activity_notation(code)
            same_code = notation == pick.link.code
            system: str | None
            fact_code: str | None
            if translated:
                # Rev. 2 data for a Rev. 2.1 request: say which Rev. 2 code was queried and how
                # it corresponds; the fact is a Rev. 2 code's, never the requested 2.1 code's.
                how = "exact" if pick.link.exact and same_code else "partial"
                tag = f"; matches {extra['requested']} ({how} correspondence)"
                system, fact_code = "nace_r2", notation
                fallback_from = None if same_code else pick.link.code
            else:
                tag = ""
                exact = is_requested_code(requested, code)
                system = raw.ref.industry_system if exact else None
                fact_code = requested if exact else None
                fallback_from = None if exact else requested
            for obs in observations:
                if (
                    obs.dims.get("nace_r2") != code
                    or obs.year != pick.year
                    or obs.dims.get("indic_sbs") not in by_code
                ):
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
                            f"{pick.year}{source_unit}{tag}"
                        ),
                        unit=ind.unit,
                        scale=ind.scale,
                        currency=ind.currency,
                        series_id=f"{DATASET}:{ind.code}:{obs.dims.get('geo')}:{code}",
                        industry_system=system,
                        industry_code=fact_code,
                        notes={
                            "classification": "NACE Rev. 2",
                            "activity": code,
                            "measure": name,
                            **(
                                {
                                    "requested": extra["requested"],
                                    "correspondence": "exact" if how == "exact" else "partial",
                                }
                                if translated
                                else {}
                            ),
                            **({"fallback_from": fallback_from} if fallback_from else {}),
                            **(
                                {"source_unit": f"{ind.source_unit} ({scale_label(ind.scale)})"}
                                if ind.source_unit
                                else {}
                            ),
                        },
                    )
                )
        return drafts
