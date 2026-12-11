"""OECD Structural and Demographic Business Statistics (SDBS) by ISIC Rev. 4 activity (no key).

Dataflow `OECD.SDD.TPS,DSD_SDBSBSC_ISIC4@DF_SDBS_ISIC4,1.0` ("Structural business statistics
by size class and economic activity") through the OECD SDMX REST API as SDMX-JSON 1.0. Covers
OECD members (including the United States) and a few partners. One request asks for the class,
group and division of the requested code, all size classes combined; the finest level with data
is used. Money is in national currency with the SDMX unit multiplier (usually millions), which
is applied in the fact and named in the label.

Industry codes: the dataflow is ISIC Rev. 4. A NACE Rev. 2.1 code is translated through the
stored official correspondence chain (NACE Rev. 2.1 - NACE Rev. 2 - ISIC Rev. 4) and every
linked ISIC activity is queried, one fact per activity labelled with its code and the kind of
correspondence (apps/taxonomy/nace.py).

The OECD API is strictly rate-limited (about one request a minute in data_sources.json) and
refuses `lastNObservations`, so "latest" asks for everything since LATEST_START.
"""

from __future__ import annotations

from dataclasses import dataclass

from apps.sources.connectors.base import FactDraft, RawResponse, SeriesQuery, SeriesRef
from apps.sources.connectors.sdmx_base import (
    ActivityLink,
    SdmxConnector,
    activity_notation,
    activity_plan,
    is_requested_code,
    iso3,
    load_json,
    national_currency,
    parse_sdmx_json,
    pick_activities,
    scale_label,
    unit_multiplier,
)

API_ROOT = "https://sdmx.oecd.org/public/rest"
DATAFLOW = "OECD.SDD.TPS,DSD_SDBSBSC_ISIC4@DF_SDBS_ISIC4,1.0"
DATASET_TITLE = "Structural business statistics by size class and economic activity (ISIC Rev. 4)"
HUMAN_URL = (
    "https://data-explorer.oecd.org/vis?df[ds]=dsDisseminateFinalDMZ"
    "&df[id]=DSD_SDBSBSC_ISIC4%40DF_SDBS_ISIC4&df[ag]=OECD.SDD.TPS"
)
LATEST_START = "2015"


@dataclass(frozen=True)
class Measure:
    code: str
    label: str
    unit: str


# measure name → SDBS measure; money units come from UNIT_MEASURE (XDC = national currency)
MEASURES: dict[str, Measure] = {
    "enterprises": Measure("ENTR", "Number of enterprises", "count"),
    "persons_employed": Measure("EMPN", "Persons employed", "persons"),
    "employees": Measure("EMPE", "Employees", "persons"),
    "turnover": Measure("TUTT", "Turnover", "money"),
}
_PEOPLE_OR_COUNT_UNITS = frozenset({"ENT", "PS", "EST"})


class OECDConnector(SdmxConnector):
    slug = "oecd"

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        area = iso3(query.geography)
        measures = [m for m in (query.measures or tuple(MEASURES)) if m in MEASURES]
        if area is None or not measures:
            return []
        plan = activity_plan(query.industry_system, query.industry_code, "isic_r4")
        if not plan.links:
            return []
        codes = list(dict.fromkeys(c for link in plan.links for c in link.candidates))
        key = ".".join(
            ["A", area, "+".join(MEASURES[m].code for m in measures), "+".join(codes), "_T", ""]
        )
        params = self.time_params(query.year, latest=(("startPeriod", LATEST_START),))
        params += [("dimensionAtObservation", "AllDimensions"), ("format", "jsondata")]
        return [
            SeriesRef(
                source_slug=self.slug,
                dataset_external_id="DSD_SDBSBSC_ISIC4@DF_SDBS_ISIC4",
                dataset_title=DATASET_TITLE,
                url=f"{API_ROOT}/data/{DATAFLOW}/{key}",
                params=tuple(params),
                geography=query.geography.upper(),
                period_label=str(query.year) if query.year else "latest",
                industry_system=query.industry_system,
                industry_code=query.industry_code,
                human_url=HUMAN_URL,
                extra=(
                    ("links", tuple((li.code, li.exact, li.candidates) for li in plan.links)),
                    ("translated", plan.translated),
                    ("requested", plan.requested),
                    ("year", query.year),
                ),
            )
        ]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        observations = parse_sdmx_json(load_json(raw.content))
        extra = raw.ref.extra_dict()
        requested = raw.ref.industry_code
        translated = bool(extra.get("translated"))
        by_code = {m.code: (name, m) for name, m in MEASURES.items()}
        geography = raw.ref.geography
        links = [ActivityLink(c, e, tuple(cand)) for c, e, cand in extra["links"]]
        picks = pick_activities(
            links,
            lambda code: [
                o
                for o in observations
                if o.dims.get("ACTIVITY") == code and o.dims.get("SIZE_CLASS", "_T") == "_T"
            ],
            extra["year"],
        )
        drafts = []
        for pick in picks:
            code = pick.sdmx_code
            year = pick.year
            notation = activity_notation(code)
            same_code = notation.replace(".", "") == pick.link.code
            system: str | None
            fact_code: str | None
            if translated:
                # NACE Rev. 2.1 request: the ISIC Rev. 4 activity actually queried and how the
                # official correspondence links it to the requested code.
                how = "exact" if pick.link.exact and same_code else "partial"
                tag = f"; matches {extra['requested']} ({how} correspondence)"
                system, fact_code = "isic_r4", notation.replace(".", "")
                fallback_from = None if same_code else pick.link.code
            else:
                tag = ""
                exact = is_requested_code(requested, code)
                system = raw.ref.industry_system if exact else None
                fact_code = requested if exact else None
                fallback_from = None if exact else requested
            for obs in observations:
                if (
                    obs.dims.get("ACTIVITY") != code
                    or obs.dims.get("SIZE_CLASS", "_T") != "_T"
                    or obs.year != year
                    or obs.dims.get("MEASURE") not in by_code
                ):
                    continue
                name, measure = by_code[obs.dims["MEASURE"]]
                unit_code = obs.dims.get("UNIT_MEASURE", "")
                scale = unit_multiplier(obs)
                currency = None
                if measure.unit == "money":
                    currency = national_currency(geography) if unit_code == "XDC" else None
                    if unit_code in ("USD", "EUR"):
                        currency = unit_code
                    if currency is None:
                        continue  # cannot say which currency: skip rather than guess
                elif unit_code not in _PEOPLE_OR_COUNT_UNITS:
                    continue
                in_source = f"{scale_label(scale)} of {currency}" if currency else ""
                if not currency and scale != 1:
                    in_source = scale_label(scale)
                suffix = f" ({in_source} in source)" if in_source else ""
                drafts.append(
                    self.draft(
                        raw,
                        obs,
                        label=(
                            f"OECD SDBS: {measure.label}, ISIC Rev. 4 {notation} "
                            f"{obs.names.get('ACTIVITY', '')}, "
                            f"{obs.names.get('REF_AREA', geography)}, {year}{suffix}{tag}"
                        ),
                        unit=measure.unit,
                        scale=scale,
                        currency=currency,
                        series_id=f"SDBS:{measure.code}:{obs.dims.get('REF_AREA')}:{code}",
                        industry_system=system,
                        industry_code=fact_code,
                        notes={
                            "classification": "ISIC Rev. 4",
                            "activity": code,
                            "measure": name,
                            "unit_measure": unit_code,
                            **({"requested": extra["requested"]} if translated else {}),
                            **({"fallback_from": fallback_from} if fallback_from else {}),
                        },
                    )
                )
        return drafts
