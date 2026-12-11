"""ILOSTAT employment by economic activity (ISIC Rev. 4) and country (no key).

Uses the ILO SDMX REST API (SDMX-JSON 2.0), not the bulk files: one small query per question
is enough for Phase 2, so DuckDB bulk loading is not used.

- Division level: `DF_EMP_TEMP_SEX_EC2_NB` ("Employment by sex and economic activity - ISIC
  level 2"), e.g. EC2_ISIC4_J62.
- Section level / total: `DF_EMP_TEMP_SEX_ECO_NB`, e.g. ECO_ISIC4_J or ECO_ISIC4_TOTAL. Used
  when the code is a section letter, when no code is given, or when the country publishes
  nothing at division level (the fact then names the section and records the fallback).

Both sexes. Values are published in thousands of persons and converted to persons in the fact.
Employment here follows labour force surveys (includes informal and self-employment).
"""

from __future__ import annotations

from dataclasses import replace

from apps.sources.connectors.base import FactDraft, RawResponse, SeriesQuery, SeriesRef
from apps.sources.connectors.sdmx_base import (
    NO_DATA_STATUSES,
    SdmxConnector,
    activity_plan,
    iso3,
    load_json,
    parse_sdmx_json,
    pick_year,
    scale_label,
    unit_multiplier,
)

API_ROOT = "https://sdmx.ilo.org/rest/data"
DIVISION_FLOW = "DF_EMP_TEMP_SEX_EC2_NB"
SECTION_FLOW = "DF_EMP_TEMP_SEX_ECO_NB"
TITLES = {
    DIVISION_FLOW: "Employment by sex and economic activity - ISIC level 2",
    SECTION_FLOW: "Employment by sex and economic activity",
}
HUMAN_URL = "https://ilostat.ilo.org/data/"
LATEST = (("lastNObservations", "5"),)


class ILOSTATConnector(SdmxConnector):
    slug = "ilostat"

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        area = iso3(query.geography)
        if area is None:
            return []
        if not query.industry_code:
            return [self._ref(query, area, SECTION_FLOW, "ECO_ISIC4_TOTAL")]
        # NACE Rev. 2.1 codes are translated to the ISIC Rev. 4 activities the official
        # correspondence links them to (one request per distinct division); never sent as ISIC.
        plan = activity_plan(query.industry_system, query.industry_code, "isic_r4")
        refs: list[SeriesRef] = []
        for link in plan.links:
            codes = list(link.candidates)
            finest = codes[0]
            section = finest[0]
            if len(finest) == 1:
                ref = self._ref(query, area, SECTION_FLOW, f"ECO_ISIC4_{section}")
            else:
                division = codes[-1]  # e.g. J62
                ref = self._ref(query, area, DIVISION_FLOW, f"EC2_ISIC4_{division}")
                ref = replace(ref, extra=(*ref.extra, ("section", section)))
            if plan.translated:
                ref = replace(ref, extra=(*ref.extra, ("requested", plan.requested)))
            if all(r.params != ref.params or r.url != ref.url for r in refs):
                refs.append(ref)
        return refs

    def _ref(self, query: SeriesQuery, area: str, flow: str, activity: str) -> SeriesRef:
        key = f"{area}.A.EMP_TEMP_NB.SEX_T.{activity}"
        params = self.time_params(query.year, latest=LATEST)
        params += [("dimensionAtObservation", "AllDimensions"), ("format", "jsondata")]
        return SeriesRef(
            source_slug=self.slug,
            dataset_external_id=flow,
            dataset_title=TITLES[flow],
            url=f"{API_ROOT}/ILO,{flow},1.0/{key}",
            params=tuple(params),
            geography=query.geography.upper(),
            period_label=str(query.year) if query.year else "latest",
            industry_system=query.industry_system,
            industry_code=query.industry_code,
            human_url=HUMAN_URL,
            extra=(("activity", activity), ("year", query.year)),
        )

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        raw = self._get(ref)
        extra = ref.extra_dict()
        if raw.http_status in NO_DATA_STATUSES and "section" in extra:
            # Nothing at division level for this country: fall back to the section.
            query = SeriesQuery(
                geography=ref.geography,
                industry_system=ref.industry_system,
                industry_code=ref.industry_code,
                year=extra["year"],
            )
            area = ref.url.rsplit("/", 1)[1].split(".")[0]
            fallback = self._ref(query, area, SECTION_FLOW, f"ECO_ISIC4_{extra['section']}")
            carried = tuple((k, v) for k, v in ref.extra if k == "requested")
            fallback = replace(fallback, extra=(*fallback.extra, *carried, ("fallback", True)))
            raw = self._get(fallback)
        if raw.http_status in NO_DATA_STATUSES:
            return []
        self._expect(raw, 200)
        return [raw]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        observations = [
            o
            for o in parse_sdmx_json(load_json(raw.content))
            if o.dims.get("SEX") == "SEX_T" and o.attrs.get("UNIT_MEASURE", "PS") == "PS"
        ]
        extra = raw.ref.extra_dict()
        year = pick_year(observations, extra["year"])
        if year is None:
            return []
        activity = str(extra["activity"])
        requested = raw.ref.industry_code
        division_level = activity.startswith("EC2_")
        # Linked to the requested code only when it is the division or section itself.
        wanted = (requested or "").replace(".", "").upper()
        translated = "requested" in extra  # a NACE Rev. 2.1 request: never "the same code"
        exact = (
            not translated
            and bool(wanted)
            and wanted == (activity[-2:] if division_level else activity.rsplit("_", 1)[1])
        )
        tag = f"; matches {extra['requested']} (partial correspondence)" if translated else ""
        drafts = []
        for obs in observations:
            if obs.year != year:
                continue
            scale = unit_multiplier(obs)
            activity_dim = "EC2" if division_level else "ECO"
            activity_name = obs.names.get(activity_dim, activity)
            in_source = f" ({scale_label(scale)} of persons in source)" if scale != 1 else ""
            drafts.append(
                self.draft(
                    raw,
                    obs,
                    label=(
                        f"ILOSTAT: Employment, ISIC Rev. 4 {activity_name}, "
                        f"{obs.names.get('REF_AREA', raw.ref.geography)}, {year}{in_source}{tag}"
                    ),
                    unit="persons",
                    scale=scale,
                    series_id=f"{raw.ref.dataset_external_id}:{obs.dims.get('REF_AREA')}:"
                    f"{obs.dims.get(activity_dim, activity)}",
                    industry_system=raw.ref.industry_system if exact else None,
                    industry_code=requested if exact else None,
                    notes={
                        "classification": "ISIC Rev. 4",
                        "activity": activity,
                        "measure": "employment",
                        **({"source": obs.attrs["SOURCE"]} if obs.attrs.get("SOURCE") else {}),
                        **(
                            {"fallback_from": requested}
                            if requested and not (exact or translated)
                            else {}
                        ),
                        **({"requested": extra["requested"]} if translated else {}),
                    },
                )
            )
            break  # one series: both sexes, one activity
        return drafts
