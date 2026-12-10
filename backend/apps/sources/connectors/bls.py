"""BLS Quarterly Census of Employment and Wages (QCEW) through the BLS Public Data API v2.

QCEW counts every establishment covered by unemployment insurance, by NAICS code and area.
Series IDs (prefix EN) are built as

    EN U <area:5> <data type:1> <size:1> <ownership:1> <industry>

e.g. ENUUS000205541940 = US, establishments, all sizes, private, NAICS 541940. With
`annualaverage` the API adds the annual figure to each series (period M13 for monthly
employment, Q05 for quarterly establishments and wages, A01 for average annual pay); only
those annual values become facts. Total wages are published in thousands of dollars.

The registration key travels in the POST body (`registrationkey`) and is scrubbed from the
stored snapshot; it is never part of the SeriesRef.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from apps.sources.connectors.base import (
    BaseConnector,
    ConnectorError,
    FactDraft,
    RawResponse,
    SeriesQuery,
    SeriesRef,
    annual_period,
    json_pointer,
)
from apps.sources.connectors.census_common import STATE_FIPS

API_URL = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
HUMAN_URL = "https://www.bls.gov/cew/"
SIZE_ALL = "0"
OWNERSHIP_PRIVATE = "5"

# NAICS sectors that QCEW publishes only as ranges.
_SECTOR_RANGES = {"31": "31-33", "32": "31-33", "33": "31-33", "44": "44-45", "45": "44-45",
                  "48": "48-49", "49": "48-49"}  # fmt: skip


@dataclass(frozen=True)
class QCEWMeasure:
    data_type: str
    annual_period: str  # the period code of the annual value
    label: str
    unit: str
    scale: Decimal = Decimal(1)
    currency: str | None = None


MEASURES: dict[str, QCEWMeasure] = {
    "establishments": QCEWMeasure("2", "Q05", "Establishments (QCEW annual average)", "count"),
    "employment": QCEWMeasure("1", "M13", "Employment (QCEW annual average)", "persons"),
    "total_wages": QCEWMeasure(
        "3", "Q05", "Total annual wages (QCEW)", "money", Decimal(1000), "USD"
    ),
    "average_annual_pay": QCEWMeasure(
        "5", "A01", "Average annual pay (QCEW)", "money", Decimal(1), "USD"
    ),
}
DEFAULT_MEASURES = ("establishments", "employment", "total_wages", "average_annual_pay")


def qcew_area(geography: str) -> str | None:
    if geography == "US":
        return "US000"
    if geography.startswith("US-") and geography[3:] in STATE_FIPS:
        return f"{STATE_FIPS[geography[3:]]}000"
    return None


def qcew_industry(naics_code: str) -> str:
    return _SECTOR_RANGES.get(naics_code, naics_code) if len(naics_code) == 2 else naics_code


def series_id(area: str, data_type: str, industry: str) -> str:
    return f"ENU{area}{data_type}{SIZE_ALL}{OWNERSHIP_PRIVATE}{industry}"


class BLSConnector(BaseConnector):
    slug = "bls"
    default_tier = "A"

    @staticmethod
    def latest_year() -> int:
        return date.today().year - 1  # QCEW annual averages follow about nine months later

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        if query.industry_system not in (None, "naics_2022") or not query.industry_code:
            return []
        code = query.industry_code
        area = qcew_area(query.geography)
        if area is None or not code.isdigit() or not 2 <= len(code) <= 6:
            return []
        measures = [m for m in (query.measures or DEFAULT_MEASURES) if m in MEASURES]
        if not measures:
            return []
        industry = qcew_industry(code)
        end_year = query.year or self.latest_year()
        start_year = end_year if query.year else end_year - 1
        ids = tuple(series_id(area, MEASURES[m].data_type, industry) for m in measures)
        return [
            SeriesRef(
                source_slug=self.slug,
                dataset_external_id=f"QCEW/{area}/{industry}",
                dataset_title="Quarterly Census of Employment and Wages",
                url=API_URL,
                params=(),
                method="POST",
                json_body=(
                    ("seriesid", ids),
                    ("startyear", str(start_year)),
                    ("endyear", str(end_year)),
                    ("annualaverage", True),
                ),
                geography=query.geography,
                period_label=str(end_year),
                industry_system="naics_2022",
                industry_code=code,
                human_url=HUMAN_URL,
                extra=(
                    ("measures", dict(zip(ids, measures, strict=True))),
                    ("industry", industry),
                ),
            )
        ]

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        raw = self._get(ref, secret_params={"registrationkey": self.api_key() or ""})
        self._expect(raw, 200)
        body = json.loads(raw.content)
        if body.get("status") != "REQUEST_SUCCEEDED":
            messages = "; ".join(str(m) for m in body.get("message", []))[:300]
            raise ConnectorError(f"bls: {body.get('status', 'error')}: {messages}")
        return [raw]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        body = json.loads(raw.content, parse_float=Decimal)
        extra = raw.ref.extra_dict()
        measure_by_series: dict[str, str] = extra["measures"]
        code = raw.ref.industry_code or ""
        industry = extra["industry"]
        drafts: list[FactDraft] = []
        series_list: list[dict[str, Any]] = body.get("Results", {}).get("series", [])
        for s_index, series in enumerate(series_list):
            sid = series.get("seriesID", "")
            if sid not in measure_by_series:
                continue
            measure = MEASURES[measure_by_series[sid]]
            for d_index, obs in enumerate(series.get("data", [])):
                if obs.get("period") != measure.annual_period:
                    continue
                cell = str(obs.get("value", "")).replace(",", "").strip()
                if not cell or not cell.replace(".", "", 1).isdigit():
                    continue  # "-" or blank: not disclosable
                year = int(obs["year"])
                period, start, end = annual_period(year)
                scale_note = " ($1,000s in source)" if measure.scale == 1000 else ""
                drafts.append(
                    FactDraft(
                        label=(
                            f"{measure.label}, private ownership, NAICS {industry}, "
                            f"{raw.ref.geography}, {year}{scale_note}"
                        ),
                        value=Decimal(cell) * measure.scale,
                        unit=measure.unit,
                        currency=measure.currency,
                        price_basis="nominal" if measure.currency else None,
                        period_label=period,
                        period_start=start,
                        period_end=end,
                        geography=raw.ref.geography,
                        series_id=sid,
                        extraction_path=json_pointer(
                            "Results", "series", s_index, "data", d_index, "value"
                        ),
                        source_url=raw.ref.human_url,
                        industry_system="naics_2022",
                        industry_code=code if industry == code else None,
                        notes={"scale": str(measure.scale), "ownership": "private"},
                    )
                )
        return drafts
