"""SEC EDGAR XBRL company facts: annual revenue of a listed company (tier B, no key).

SEC asks for a descriptive User-Agent with a contact address (SEC_USER_AGENT) and at most
10 requests a second.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

from django.conf import settings

from apps.sources.connectors.base import (
    BaseConnector,
    CitationSubject,
    FactDraft,
    MissingApiKey,
    RawResponse,
    SeriesQuery,
    SeriesRef,
    json_pointer,
)

API_ROOT = "https://data.sec.gov/api/xbrl/companyconcept"
REVENUE_CONCEPTS = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
)
MAX_YEARS = 5


def _cik(value: str) -> str:
    digits = "".join(ch for ch in value if ch.isdigit())
    if not digits or len(digits) > 10:
        raise ValueError("CIK must be 1–10 digits")
    return digits.zfill(10)


class SECEdgarConnector(BaseConnector):
    slug = "sec_edgar"
    default_tier = "B"

    def _ref(self, cik: str, concept: str) -> SeriesRef:
        return SeriesRef(
            source_slug=self.slug,
            dataset_external_id=f"companyconcept/us-gaap/{concept}",
            dataset_title=f"XBRL company concept us-gaap:{concept}",
            url=f"{API_ROOT}/CIK{cik}/us-gaap/{concept}.json",
            params=(),
            geography="WLD",
            period_label="annual",
            human_url=f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}",
            extra=(("cik", cik), ("concept", concept)),
        )

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        if not query.entity_id:
            return []
        return [self._ref(_cik(query.entity_id), REVENUE_CONCEPTS[0])]

    def _headers(self) -> dict[str, str]:
        agent = settings.SEC_USER_AGENT
        if not agent or "example.com" in agent:
            raise MissingApiKey("sec_edgar: set SEC_USER_AGENT to 'TamSquare/0.1 <contact email>'")
        return {"User-Agent": agent}

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        """Companies switch revenue tags over time: use the first tag with a recent 10-K."""
        cik = ref.extra_dict()["cik"]
        fallback: RawResponse | None = None
        for concept in REVENUE_CONCEPTS:
            raw = self._get(self._ref(cik, concept), headers=self._headers())
            if raw.http_status == 404:
                continue  # the company never reported this tag
            self._expect(raw, 200)
            latest_filed = max(
                (
                    e.get("filed", "")
                    for e in json.loads(raw.content).get("units", {}).get("USD", [])
                    if e.get("form") == "10-K"
                ),
                default="",
            )
            if latest_filed >= f"{date.today().year - 2}":
                return [raw]
            fallback = fallback or raw
        return [fallback] if fallback else []

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        body = json.loads(raw.content)
        entity = body.get("entityName", "company")
        entries: list[dict[str, Any]] = body.get("units", {}).get("USD", [])
        # Annual figures from 10-K filings; the same period appears in later filings as a
        # comparative, so keep the most recently filed value for each (start, end).
        latest: dict[tuple[str, str], tuple[int, dict[str, Any]]] = {}
        for i, e in enumerate(entries):
            if e.get("form") != "10-K" or e.get("fp") != "FY" or "start" not in e:
                continue
            start, end = date.fromisoformat(e["start"]), date.fromisoformat(e["end"])
            if not 350 <= (end - start).days <= 380:
                continue
            key = (e["start"], e["end"])
            if key not in latest or e["filed"] > latest[key][1]["filed"]:
                latest[key] = (i, e)
        chosen = sorted(latest.values(), key=lambda item: item[1]["end"], reverse=True)[:MAX_YEARS]
        concept = raw.ref.extra_dict()["concept"]
        drafts = []
        for i, e in chosen:
            start, end = date.fromisoformat(e["start"]), date.fromisoformat(e["end"])
            drafts.append(
                FactDraft(
                    label=f"{entity} revenue (us-gaap:{concept}), fiscal year ending {e['end']}",
                    value=Decimal(str(e["val"])),
                    unit="money",
                    currency="USD",
                    price_basis="nominal",
                    period_label=f"FY{end.year}",
                    period_start=start,
                    period_end=end,
                    geography="WLD",
                    series_id=f"CIK{raw.ref.extra_dict()['cik']}:{concept}",
                    extraction_path=json_pointer("units", "USD", i, "val"),
                    source_url=(
                        "https://www.sec.gov/Archives/edgar/data/"
                        f"{int(raw.ref.extra_dict()['cik'])}/{e['accn'].replace('-', '')}/"
                    ),
                    release_date=date.fromisoformat(e["filed"]),
                    notes={"accession": e["accn"], "form": e["form"]},
                )
            )
        return drafts

    def citation_publisher(self, subject: CitationSubject) -> str:
        return f"{self.source.publisher}, EDGAR"

    def citation_title(self, subject: CitationSubject) -> str:
        if subject.label:
            return subject.label  # names the company, the concept and the fiscal year
        return subject.dataset_title

    def citation_details(self, subject: CitationSubject) -> list[str]:
        cik, concept = subject.extra.get("cik"), subject.extra.get("concept")
        if subject.series_id.startswith("CIK") and ":" in subject.series_id:
            cik_part, concept = subject.series_id.split(":", 1)
            cik = cik_part.removeprefix("CIK")
        details = ["XBRL Company Concept API (data.sec.gov)"]
        if cik:
            details.append(f"CIK {cik}")
        if concept:
            details.append(f"us-gaap:{concept}")
        details.append("annual figures from Form 10-K filings")
        details.append(f"period {subject.period_label}")
        return details
