"""Shared code for the Census Bureau Data API (api.census.gov).

Responses are a JSON array of rows; row 0 is the header. Dollar values are published in
thousands of dollars ($1,000) and are converted to dollars in the fact (the label says so).

Each dataset year is published with one NAICS vintage (the `NAICS2017` or `NAICS2022`
variable); refs and facts carry that vintage as their industry system (`naics_2017` or
`naics_2022`). A requested code is passed through unchanged, so a 2022 NAICS code queried
against a 2017-vintage dataset matches only where the code is the same in both vintages.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from apps.sources.connectors.base import (
    BaseConnector,
    CitationSubject,
    ConnectorError,
    FactDraft,
    RawResponse,
    SeriesQuery,
    SeriesRef,
    annual_period,
    json_pointer,
    sentence,
)

API_ROOT = "https://api.census.gov/data"

# Required by the Census Bureau API terms of service on any product that uses the API.
CENSUS_API_NOTICE = (
    "This product uses the Census Bureau Data API but is not endorsed or certified by the "
    "Census Bureau."
)
NAICS_SYSTEMS = ("naics_2017", "naics_2022")

# ISO 3166-2 (US-XX) → state FIPS code.
STATE_FIPS: dict[str, str] = {
    "AL": "01", "AK": "02", "AZ": "04", "AR": "05", "CA": "06", "CO": "08", "CT": "09",
    "DE": "10", "DC": "11", "FL": "12", "GA": "13", "HI": "15", "ID": "16", "IL": "17",
    "IN": "18", "IA": "19", "KS": "20", "KY": "21", "LA": "22", "ME": "23", "MD": "24",
    "MA": "25", "MI": "26", "MN": "27", "MS": "28", "MO": "29", "MT": "30", "NE": "31",
    "NV": "32", "NH": "33", "NJ": "34", "NM": "35", "NY": "36", "NC": "37", "ND": "38",
    "OH": "39", "OK": "40", "OR": "41", "PA": "42", "RI": "44", "SC": "45", "SD": "46",
    "TN": "47", "TX": "48", "UT": "49", "VT": "50", "VA": "51", "WA": "53", "WV": "54",
    "WI": "55", "WY": "56", "PR": "72",
}  # fmt: skip


@dataclass(frozen=True)
class Measure:
    variable: str
    label: str
    unit: str
    scale: Decimal = Decimal(1)
    currency: str | None = None


def naics_system(variable: str) -> str:
    """Census NAICS variable → taxonomy system slug: 'NAICS2017' → 'naics_2017'."""
    return f"naics_{variable.removeprefix('NAICS')}"


def census_geo(geography: str) -> str:
    if geography == "US":
        return "us:*"
    if geography.startswith("US-") and geography[3:] in STATE_FIPS:
        return f"state:{STATE_FIPS[geography[3:]]}"
    raise ConnectorError(f"Census data covers US geographies only, not {geography!r}")


class CensusConnector(BaseConnector):
    """Subclasses set the dataset path, NAICS variable, measures and available years."""

    dataset_path: str  # e.g. "cbp"
    dataset_title: str
    human_url: str
    naics_variable_by_year: dict[int, str]
    measures: tuple[Measure, ...]
    code_fallback_lengths: tuple[int, ...] = ()  # e.g. (5, 4) for Nonemployer

    @property
    def latest_year(self) -> int:
        return max(self.naics_variable_by_year)

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        if query.industry_system not in (None, *NAICS_SYSTEMS) or not query.industry_code:
            return []
        if not (query.geography == "US" or query.geography.startswith("US-")):
            return []
        wanted = query.year or self.latest_year
        earlier = [y for y in self.naics_variable_by_year if y <= wanted]
        year = max(earlier) if earlier else self.latest_year  # latest release at or before
        return [self._ref(query.geography, query.industry_code, year)]

    def _ref(self, geography: str, code: str, year: int) -> SeriesRef:
        naics_var = self.naics_variable_by_year[year]
        variables = ",".join([*(m.variable for m in self.measures), f"{naics_var}_LABEL"])
        return SeriesRef(
            source_slug=self.slug,
            dataset_external_id=f"{self.dataset_path}/{year}",
            dataset_title=f"{self.dataset_title} {year}",
            url=f"{API_ROOT}/{year}/{self.dataset_path}",
            params=(("get", variables), ("for", census_geo(geography)), (naics_var, code)),
            geography=geography,
            period_label=str(year),
            industry_system=naics_system(naics_var),
            industry_code=code,
            human_url=self.human_url,
            extra=(("year", year), ("naics_variable", naics_var), ("requested_code", code)),
        )

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        key = self.api_key(required=False)
        secret = {"key": key} if key else {}
        raw = self._get(ref, secret_params=secret)
        if raw.http_status == 204 and self.code_fallback_lengths:
            # Not published at this level: try the parent code (recorded on the fact).
            code = ref.extra_dict()["requested_code"]
            for length in self.code_fallback_lengths:
                if len(code) <= length:
                    continue
                parent = code[:length]
                fallback = self._ref(ref.geography, parent, ref.extra_dict()["year"])
                fallback = replace(fallback, extra=(*fallback.extra, ("fallback_from", code)))
                raw = self._get(fallback, secret_params=secret)
                if raw.http_status != 204:
                    break
        if raw.http_status == 204:
            return []
        self._expect(raw, 200)
        return [raw]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        rows: list[list[Any]] = json.loads(raw.content)
        if len(rows) < 2:
            return []
        header = rows[0]
        extra = raw.ref.extra_dict()
        naics_var = extra["naics_variable"]
        year = int(extra["year"])
        code_index = header.index(naics_var)
        label_index = header.index(f"{naics_var}_LABEL")
        system = naics_system(naics_var)
        vintage = naics_var.removeprefix("NAICS")
        _, start, end = annual_period(year)
        drafts: list[FactDraft] = []
        for row_index, row in enumerate(rows[1:], start=1):
            code = str(row[code_index])
            industry_title = str(row[label_index])
            fallback = extra.get("fallback_from")
            code_note = (
                f"{vintage} NAICS {code} (parent of {fallback}; not published at "
                f"{len(fallback)} digits)"
                if fallback
                else f"{vintage} NAICS {code}"
            )
            for measure in self.measures:
                col = header.index(measure.variable)
                cell = row[col]
                if cell in (None, "", "N", "X", "D", "S"):
                    continue  # suppressed or not available
                value = Decimal(str(cell)) * measure.scale
                scale_note = " ($1,000s in source)" if measure.scale == 1000 else ""
                drafts.append(
                    FactDraft(
                        label=f"{measure.label}, {code_note} {industry_title}, {year}{scale_note}",
                        value=value,
                        unit=measure.unit,
                        currency=measure.currency,
                        price_basis="nominal" if measure.currency else None,
                        period_label=str(year),
                        period_start=start,
                        period_end=end,
                        geography=raw.ref.geography,
                        series_id=f"{measure.variable}:{naics_var}={code}",
                        extraction_path=json_pointer(row_index, col),
                        source_url=raw.ref.human_url,
                        industry_system=system,
                        industry_code=code if not fallback else None,
                        notes={"scale": str(measure.scale), "naics_vintage": naics_var},
                    )
                )
        return drafts

    # --- citation -----------------------------------------------------------------------------
    def _citation_year(self, subject: CitationSubject) -> int | None:
        if "year" in subject.extra:
            return int(subject.extra["year"])
        tail = subject.dataset_id.rsplit("/", 1)[-1]
        return int(tail) if tail.isdigit() else None

    def citation_details(self, subject: CitationSubject) -> list[str]:
        year = self._citation_year(subject)
        naics_var = self.naics_variable_by_year.get(year) if year else None
        details = [
            f"Census Bureau Data API dataset {API_ROOT}/{year}/{self.dataset_path}"
            if year
            else f"Census Bureau Data API dataset {self.dataset_path}"
        ]
        if subject.series_id and ":" in subject.series_id:
            variable, _, code_part = subject.series_id.partition(":")
            details.append(f"variable {variable}")
            var_name, _, code = code_part.partition("=")
            details.append(f"{var_name} code {code} ({var_name.removeprefix('NAICS')} NAICS)")
        else:
            details.append("variables " + ", ".join(m.variable for m in self.measures))
            requested = subject.extra.get("requested_code") or subject.industry_code
            if requested and naics_var:
                vintage = naics_var.removeprefix("NAICS")
                details.append(f"{naics_var} code {requested} ({vintage} NAICS)")
        details.append(f"geography {subject.geography}")
        details.append(f"reference year {subject.period_label}")
        return details

    def citation_attribution(self) -> str:
        text = super().citation_attribution()
        return (
            text if CENSUS_API_NOTICE in text else f"{sentence(text)} {CENSUS_API_NOTICE}".strip()
        )
