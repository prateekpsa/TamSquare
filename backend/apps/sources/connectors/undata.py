"""UNdata national accounts main aggregates: GDP, household consumption and population (no key).

Dataflow `ESTAT,NA_MAIN,1.9` on the UNdata SDMX web service (SDMX-JSON 2.0). REF_AREA is
ISO 3166-1 alpha-2. Money is current prices in national currency (XDC) with the SDMX unit
multiplier (millions); population is in thousands. Both scales are applied in the fact and
named in the label. Countries reporting on a fiscal year (REF_PERIOD_DETAIL, e.g. F04 for
India) get fiscal-year periods.

The registry's base URL (/ws/rest/) redirects to /legacy/ws/rest/ on the same host; the
outbound client follows it, so both hops are on the allow-list.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from apps.sources.connectors.base import FactDraft, RawResponse, SeriesQuery, SeriesRef
from apps.sources.connectors.sdmx_base import (
    SdmxConnector,
    fiscal_period,
    load_json,
    national_currency,
    parse_sdmx_json,
    pick_year,
    scale_label,
    unit_multiplier,
)

API_ROOT = "https://data.un.org/ws/rest/data"
DATAFLOW = "ESTAT,NA_MAIN,1.9"
DATASET_TITLE = "National accounts main aggregates"
HUMAN_URL = "https://data.un.org/"
LATEST = (("lastNObservations", "5"),)


@dataclass(frozen=True)
class Aggregate:
    sto: str
    sector: str
    unit_measure: str
    prices: str
    label: str
    unit: str


MEASURES: dict[str, Aggregate] = {
    "gdp": Aggregate("B1GQ", "S1", "XDC", "V", "Gross domestic product, current prices", "money"),
    "household_consumption": Aggregate(
        "P31",
        "S1M",
        "XDC",
        "V",
        "Household and NPISH individual consumption expenditure, current prices",
        "money",
    ),
    "population": Aggregate("POP", "S1", "PS", "_Z", "Total population", "persons"),
}


class UNdataConnector(SdmxConnector):
    slug = "undata"

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        geo = query.geography.upper()
        if not re.fullmatch(r"[A-Z]{2}", geo):
            return []
        measures = [m for m in (query.measures or tuple(MEASURES)) if m in MEASURES]
        if not measures:
            return []
        chosen = [MEASURES[m] for m in measures]
        # FREQ.ADJUSTMENT.REF_AREA.COUNTERPART_AREA.REF_SECTOR.COUNTERPART_SECTOR.
        # ACCOUNTING_ENTRY.STO.INSTR_ASSET.ACTIVITY.EXPENDITURE.UNIT_MEASURE.PRICES.TRANSFORMATION
        key = ".".join(
            [
                "A",
                "",
                geo,
                "",
                "+".join(sorted({a.sector for a in chosen})),
                "",
                "",
                "+".join(a.sto for a in chosen),
                "",
                "",
                "",
                "+".join(sorted({a.unit_measure for a in chosen})),
                "+".join(sorted({a.prices for a in chosen})),
                "",
            ]
        )
        params = self.time_params(query.year, latest=LATEST)
        params += [("dimensionAtObservation", "AllDimensions"), ("format", "jsondata")]
        return [
            SeriesRef(
                source_slug=self.slug,
                dataset_external_id="NA_MAIN",
                dataset_title=DATASET_TITLE,
                url=f"{API_ROOT}/{DATAFLOW}/{key}",
                params=tuple(params),
                geography=geo,
                period_label=str(query.year) if query.year else "latest",
                human_url=HUMAN_URL,
                extra=(("measures", tuple(measures)), ("year", query.year)),
            )
        ]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        observations = parse_sdmx_json(load_json(raw.content))
        extra = raw.ref.extra_dict()
        geography = raw.ref.geography
        drafts: list[FactDraft] = []
        for name in extra["measures"]:
            agg = MEASURES[name]
            matching = [
                o
                for o in observations
                if o.dims.get("STO") == agg.sto
                and o.dims.get("REF_SECTOR") == agg.sector
                and o.dims.get("UNIT_MEASURE") == agg.unit_measure
                and o.dims.get("PRICES") == agg.prices
                and o.dims.get("TRANSFORMATION", "N") == "N"
            ]
            year = pick_year(matching, extra["year"])
            if year is None:
                continue
            at_year = sorted((o for o in matching if o.year == year), key=lambda o: o.pointer)
            obs = at_year[0]  # duplicates differ only in counterpart area; values agree
            currency = None
            if agg.unit == "money":
                currency = obs.attrs.get("CURRENCY") or national_currency(geography)
                if not currency or not re.fullmatch(r"[A-Z]{3}", currency):
                    continue  # cannot say which currency: skip rather than guess
            scale = unit_multiplier(obs)
            what = f"{scale_label(scale)} of {currency}" if currency else scale_label(scale)
            in_source = f" ({what} in source)" if scale != 1 else ""
            period = None
            detail = obs.attrs.get("REF_PERIOD_DETAIL", "")
            if m := re.fullmatch(r"F(\d{2})", detail):
                period = fiscal_period(year, int(m.group(1)))
            period_label = period[0] if period else str(year)
            drafts.append(
                self.draft(
                    raw,
                    obs,
                    label=(
                        f"UNdata national accounts: {agg.label}, "
                        f"{obs.names.get('REF_AREA', geography)}, {period_label}{in_source}"
                    ),
                    unit=agg.unit,
                    scale=scale,
                    currency=currency,
                    period=period,
                    series_id=f"NA_MAIN:{agg.sto}:{agg.sector}:{geography}",
                    notes={
                        "measure": name,
                        **({"reference_period": detail} if detail else {}),
                    },
                )
            )
        return drafts
