"""BEA GDP by Industry: value added by industry, current dollars (Table 1).

BEA echoes the caller's UserID inside the response; snapshots scrub it before storage.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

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
)

API_URL = "https://apps.bea.gov/api/data"
HUMAN_URL = "https://apps.bea.gov/iTable/?reqid=1603"
BILLION = Decimal(1_000_000_000)

# NAICS sector → BEA GDP-by-industry code where BEA groups sectors.
_SECTOR_TO_BEA = {"31": "31G", "32": "31G", "33": "31G", "44": "44RT", "45": "44RT",
                  "48": "48TW", "49": "48TW"}  # fmt: skip


def bea_industry(naics_code: str) -> str:
    sector = naics_code[:2]
    return _SECTOR_TO_BEA.get(sector, sector)


class BEAConnector(BaseConnector):
    slug = "bea"

    def latest_year(self) -> int:
        return date.today().year - 2  # annual industry accounts lag about 10 months

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        if query.geography != "US" or query.industry_system not in (None, "naics_2022"):
            return []
        industry = bea_industry(query.industry_code) if query.industry_code else "ALL"
        year = query.year or self.latest_year()
        return [
            SeriesRef(
                source_slug=self.slug,
                dataset_external_id="GDPbyIndustry/1",
                dataset_title="GDP by Industry: Value Added by Industry",
                url=API_URL,
                params=(
                    ("method", "GetData"),
                    ("DataSetName", "GDPbyIndustry"),
                    ("TableID", "1"),
                    ("Frequency", "A"),
                    ("Year", str(year)),
                    ("Industry", industry),
                    ("ResultFormat", "JSON"),
                ),
                geography="US",
                period_label=str(year),
                industry_system="naics_2022",
                industry_code=query.industry_code,
                human_url=HUMAN_URL,
                extra=(("year", year), ("bea_industry", industry)),
            )
        ]

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        raw = self._get(ref, secret_params={"UserID": self.api_key() or ""})
        self._expect(raw, 200)
        api = json.loads(raw.content).get("BEAAPI", {})
        results = api.get("Results")
        error = api.get("Error") or (results.get("Error") if isinstance(results, dict) else None)
        if error:
            detail = error.get("APIErrorDescription", "error") if isinstance(error, dict) else error
            raise ConnectorError(f"bea: {detail}")
        return [raw]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        body = json.loads(raw.content, parse_float=Decimal)
        results = body["BEAAPI"]["Results"]
        result_index: int | None = None
        if isinstance(results, list):
            result_index, results = 0, results[0]
        drafts: list[FactDraft] = []
        for i, row in enumerate(results.get("Data", [])):
            year = int(row["Year"])
            _, start, end = annual_period(year)
            description = row.get("IndustrYDescription") or row.get("IndustryDescription", "")
            pointer_root: list[object] = ["BEAAPI", "Results"]
            if result_index is not None:
                pointer_root.append(result_index)
            drafts.append(
                FactDraft(
                    label=f"Value added, {description} (BEA {row['Industry']}), {year}"
                    " (billions of dollars in source)",
                    value=Decimal(str(row["DataValue"]).replace(",", "")) * BILLION,
                    unit="money",
                    currency="USD",
                    price_basis="nominal",
                    period_label=str(year),
                    period_start=start,
                    period_end=end,
                    geography="US",
                    series_id=f"GDPbyIndustry/1:{row['Industry']}",
                    extraction_path=json_pointer(*pointer_root, "Data", i, "DataValue"),
                    source_url=raw.ref.human_url,
                    industry_system=None,  # BEA industries are NAICS groups, not single codes
                    notes={"scale": str(BILLION)},
                )
            )
        return drafts

    def citation_details(self, subject: CitationSubject) -> list[str]:
        industry = subject.extra.get("bea_industry")
        if subject.series_id and ":" in subject.series_id:
            industry = subject.series_id.rsplit(":", 1)[-1]
        details = ["BEA API dataset GDPbyIndustry, TableID 1 (value added, current dollars)"]
        if industry:
            details.append(f"BEA industry code {industry}")
        details.append("annual")
        details.append(f"year {subject.period_label}")
        return details
