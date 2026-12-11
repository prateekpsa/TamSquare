"""MoSPI eSankhyiki API: Annual Survey of Industries (ASI) by NIC 2008 code (no key).

The API pages results (at most 100 rows a page) and ignores state/indicator filters, so the
connector pages until it has the all-India rows for the requested code. Money is published
in ₹ lakhs (1 lakh = 100,000) and converted to rupees in the fact.

Two behaviours of the API that the connector works around (checked against the live API):
- ASI is published at 2-, 3- and 4-digit NIC levels only. A national 5-digit sub-class such as
  28211 returns no rows, so it is queried at its 4-digit class (2821).
- Results lag: the latest year is 2024-25. A year filter beyond that returns no rows, so the
  connector retries without the year filter and keeps every published year.
"""

from __future__ import annotations

import dataclasses
import json
from decimal import Decimal
from typing import Any

from apps.sources.connectors.base import (
    BaseConnector,
    CitationSubject,
    FactDraft,
    RawResponse,
    SeriesQuery,
    SeriesRef,
    indian_fiscal_period,
    json_pointer,
)

API_URL = "https://api.mospi.gov.in/api/asi/getASIData"
HUMAN_URL = "https://esankhyiki.mospi.gov.in/"
PAGE_SIZE = 100
MAX_PAGES = 5
MAX_NIC_DIGITS = 4  # deepest level ASI publishes
_SCALE_WORDS = (
    ("crore", Decimal(10_000_000)),
    ("lakh", Decimal(100_000)),
    ("thousand", Decimal(1000)),
)
_PERSON_WORDS = ("worker", "employee", "person", "members")


def _unit_for(indicator: str, unit_text: str) -> tuple[str, Decimal, str | None]:
    """Map ASI unit text to (FactUnit, scale, currency).

    Seen in the API: '₹ lakhs', '₹ Thousand', 'Thousand Tonne', 'Thousand Kwh.', 'Thousand'
    (man-days) and '-' (plain numbers: factories, workers).
    """
    lowered = unit_text.lower()
    scale = next((s for word, s in _SCALE_WORDS if word in lowered), Decimal(1))
    if "₹" in unit_text or "rs" in lowered.split() or "rupee" in lowered:
        return "money", scale, "INR"
    if lowered.strip() in ("", "-"):
        if any(w in indicator.lower() for w in _PERSON_WORDS):
            return "persons", Decimal(1), None
        return "count", Decimal(1), None
    return "quantity", scale, None  # tonnes, kWh, man-days


class MoSPIConnector(BaseConnector):
    slug = "mospi"

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        if query.geography != "IN" or query.industry_system not in (None, "nic_2008"):
            return []
        if not query.industry_code:
            return []
        code = query.industry_code[:MAX_NIC_DIGITS]
        params: list[tuple[str, str]] = [
            ("Format", "JSON"),
            ("classification_year", "2008"),
            ("nic_code", code),
            ("limit", str(PAGE_SIZE)),
        ]
        if query.year:
            params.append(("year", f"{query.year}-{(query.year + 1) % 100:02d}"))
        return [
            SeriesRef(
                source_slug=self.slug,
                dataset_external_id="asi/getASIData",
                dataset_title="Annual Survey of Industries",
                url=API_URL,
                params=tuple(params),
                geography="IN",
                period_label=params[-1][1] if query.year else "latest",
                industry_system="nic_2008",
                industry_code=code,
                human_url=HUMAN_URL,
            )
        ]

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        pages: list[RawResponse] = []
        for page in range(1, MAX_PAGES + 1):
            raw = self._get(ref, extra_params={"page": str(page)}, page=page)
            self._expect(raw, 200)
            body = json.loads(raw.content)
            rows: list[dict[str, Any]] = body.get("data") or []
            if page == 1 and not rows and any(k == "year" for k, _ in ref.params):
                # Beyond the latest published year: ask for every year instead.
                ref = dataclasses.replace(
                    ref,
                    params=tuple(p for p in ref.params if p[0] != "year"),
                    period_label="latest",
                )
                raw = self._get(ref, extra_params={"page": str(page)}, page=page)
                self._expect(raw, 200)
                body = json.loads(raw.content)
                rows = body.get("data") or []
            pages.append(raw)
            total_pages = int((body.get("meta_data") or {}).get("totalPages") or 1)
            if page >= total_pages or any(r.get("state") != "All India" for r in rows):
                break  # all-India rows come first; once states appear we have them all
        return pages

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        body = json.loads(raw.content)
        drafts: list[FactDraft] = []
        for i, row in enumerate(body.get("data") or []):
            if row.get("state") != "All India" or row.get("sector") != "Combined":
                continue
            if str(row.get("nic_code")) != raw.ref.industry_code:
                continue
            value_text = str(row.get("value", "")).replace(",", "").strip()
            if not value_text or value_text in ("-", "NA"):
                continue
            unit, scale, currency = _unit_for(row["indicator"], str(row.get("unit", "")))
            period, start, end = indian_fiscal_period(str(row["year"]))
            unit_text = str(row.get("unit", "")).strip()
            scale_note = f" ({unit_text} in source)" if unit_text not in ("", "-") else ""
            drafts.append(
                FactDraft(
                    label=f"ASI {row['indicator']}, NIC {row['nic_code']} "
                    f"{row['nic_description']}, {period}{scale_note}",
                    value=Decimal(value_text) * scale,
                    unit=unit,
                    currency=currency,
                    price_basis="nominal" if currency else None,
                    period_label=period,
                    period_start=start,
                    period_end=end,
                    geography="IN",
                    series_id=f"ASI:{row['indicator']}:NIC2008={row['nic_code']}",
                    extraction_path=json_pointer("data", i, "value"),
                    source_url=raw.ref.human_url,
                    industry_system="nic_2008",
                    industry_code=str(row["nic_code"]),
                    notes={"scale": str(scale), "page": raw.page},
                )
            )
        return drafts

    def citation_details(self, subject: CitationSubject) -> list[str]:
        details = ["eSankhyiki API (asi/getASIData)"]
        if subject.series_id.startswith("ASI:"):
            _, indicator, code_part = subject.series_id.split(":", 2)
            details.append(f"indicator {indicator}")
            details.append(f"NIC 2008 code {code_part.partition('=')[2]}")
        elif subject.industry_code:
            details.append(f"NIC 2008 code {subject.industry_code}")
        details.append("All India, Combined sector" if subject.series_id else "India")
        details.append(f"year {subject.period_label}")
        return details
