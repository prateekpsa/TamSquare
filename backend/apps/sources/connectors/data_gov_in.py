"""Open Government Data Platform India (api.data.gov.in): curated resources (tier A).

data.gov.in hosts thousands of ministry tables with no common schema, so the connector only
reads resources described in RESOURCES: which record fields hold values (with unit, scale
and currency), the period and the state. SeriesQuery.entity_id names the resource (its
alias or resource ID); `measures` can narrow the value fields. Geography "IN" reads all
records; "IN-XX" filters on the resource's state field.

Responses look like ``{"title": ..., "field": [...], "total": N, "count": n,
"records": [{...}, ...]}``; record values are often strings. The key travels in the
`api-key` query parameter, removed from stored URLs and scrubbed from snapshots.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar

from apps.sources.connectors.base import (
    BaseConnector,
    ConnectorError,
    FactDraft,
    RawResponse,
    SeriesQuery,
    SeriesRef,
    annual_period,
    indian_fiscal_period,
    json_pointer,
)

API_ROOT = "https://api.data.gov.in/resource"
PAGE_LIMIT = 500
LAKH = Decimal(100_000)
CRORE = Decimal(10_000_000)
_SCALE_NOTES = {
    Decimal(1000): "thousands in source",
    LAKH: "lakhs in source",
    CRORE: "crore in source",
}


@dataclass(frozen=True)
class ValueField:
    field: str
    label: str
    unit: str  # FactUnit value
    scale: Decimal = Decimal(1)
    currency: str | None = None


@dataclass(frozen=True)
class Resource:
    resource_id: str
    title: str
    value_fields: tuple[ValueField, ...]
    period_field: str | None = None  # year, fiscal year ("2022-23") or date per record
    fixed_period: str | None = None  # when the whole table covers one period
    state_field: str | None = None  # record field holding a state / UT name
    state_filter: str | None = None  # filter parameter name if not filters[<state_field>]
    label_fields: tuple[str, ...] = ()  # record fields that describe the row
    human_url: str = "https://www.data.gov.in/"


RESOURCES: dict[str, Resource] = {
    "mandi_prices": Resource(
        resource_id="9ef84268-d588-465a-a308-a864a43d0070",
        title="Current daily price of various commodities from various markets (Mandi)",
        value_fields=(
            ValueField("modal_price", "Modal wholesale price per quintal", "money", currency="INR"),
        ),
        period_field="arrival_date",
        state_field="state",
        state_filter="filters[state.keyword]",
        label_fields=("commodity", "variety", "market", "district"),
        human_url=(
            "https://www.data.gov.in/resource/"
            "current-daily-price-various-commodities-various-markets-mandi"
        ),
    ),
}

# ISO 3166-2:IN subdivision codes (2023 edition) by normalised state / UT name.
STATE_CODES: dict[str, str] = {
    "andaman and nicobar islands": "AN", "andaman and nicobar": "AN", "andhra pradesh": "AP",
    "arunachal pradesh": "AR", "assam": "AS", "bihar": "BR", "chandigarh": "CH",
    "chhattisgarh": "CG", "dadra and nagar haveli and daman and diu": "DH",
    "dadra and nagar haveli": "DH", "daman and diu": "DH", "delhi": "DL",
    "nct of delhi": "DL", "goa": "GA", "gujarat": "GJ", "haryana": "HR",
    "himachal pradesh": "HP", "jammu and kashmir": "JK", "jharkhand": "JH",
    "karnataka": "KA", "kerala": "KL", "ladakh": "LA", "lakshadweep": "LD",
    "madhya pradesh": "MP", "maharashtra": "MH", "manipur": "MN", "meghalaya": "ML",
    "mizoram": "MZ", "nagaland": "NL", "odisha": "OD", "orissa": "OD", "puducherry": "PY",
    "pondicherry": "PY", "punjab": "PB", "rajasthan": "RJ", "sikkim": "SK",
    "tamil nadu": "TN", "telangana": "TS", "tripura": "TR", "uttar pradesh": "UP",
    "uttarakhand": "UK", "uttaranchal": "UK", "west bengal": "WB",
}  # fmt: skip
STATE_NAMES = {
    code: " ".join(w if w in ("and", "of") else w.capitalize() for w in name.split())
    for name, code in reversed(STATE_CODES.items())
}  # first listed name wins: the official one
_NATIONAL = frozenset({"india", "all india", "all-india", "total", "all states"})


def _norm(name: str) -> str:
    return " ".join(name.lower().replace("&", " and ").replace(".", " ").split())


def state_geography(name: str) -> str | None:
    key = _norm(name)
    if key in _NATIONAL:
        return "IN"
    code = STATE_CODES.get(key)
    return f"IN-{code}" if code else None


def parse_period(raw_value: Any) -> tuple[str, date, date] | None:
    text = str(raw_value).strip()
    if re.fullmatch(r"\d{4}", text):
        return annual_period(int(text))
    m = re.fullmatch(r"(\d{4})\s*-\s*(\d{2}|\d{4})", text)
    if m:
        return indian_fiscal_period(f"{m.group(1)}-{m.group(2)[-2:]}")
    for pattern, order in (
        (r"(\d{2})/(\d{2})/(\d{4})", "dmy"),
        (r"(\d{4})-(\d{2})-(\d{2})", "ymd"),
    ):
        m = re.fullmatch(pattern, text[:10])
        if m:
            parts = [int(g) for g in m.groups()]
            day = date(parts[2], parts[1], parts[0]) if order == "dmy" else date(*parts)
            return day.isoformat(), day, day
    return None


def _number(cell: Any) -> Decimal | None:
    if cell is None or isinstance(cell, bool):
        return None
    try:
        value = Decimal(str(cell).replace(",", "").strip())
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


class DataGovInConnector(BaseConnector):
    slug = "data_gov_in"
    default_tier = "A"
    resources: ClassVar[dict[str, Resource]] = RESOURCES

    def _resource(self, name: str) -> tuple[str, Resource] | None:
        if name in self.resources:
            return name, self.resources[name]
        for alias, resource in self.resources.items():
            if resource.resource_id == name:
                return alias, resource
        return None

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        found = self._resource((query.entity_id or "").strip())
        if found is None:
            return []
        alias, resource = found
        geo = query.geography
        params: list[tuple[str, str]] = [
            ("format", "json"),
            ("limit", str(PAGE_LIMIT)),
            ("offset", "0"),
        ]
        if geo.startswith("IN-") and resource.state_field:
            name = STATE_NAMES.get(geo[3:])
            if name is None:
                return []
            params.append((resource.state_filter or f"filters[{resource.state_field}]", name))
        elif geo != "IN":
            return []
        fields = [f.field for f in resource.value_fields]
        wanted = [m for m in query.measures if m in fields] if query.measures else fields
        if not wanted:
            return []
        return [
            SeriesRef(
                source_slug=self.slug,
                dataset_external_id=f"resource/{resource.resource_id}",
                dataset_title=resource.title,
                url=f"{API_ROOT}/{resource.resource_id}",
                params=tuple(params),
                geography=geo,
                period_label=resource.fixed_period or "as published",
                frequency="irregular",
                human_url=resource.human_url,
                extra=(("resource", alias), ("fields", tuple(wanted))),
            )
        ]

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        raw = self._get(ref, secret_params={"api-key": self.api_key() or ""})
        self._expect(raw, 200)
        body = json.loads(raw.content)
        if str(body.get("status", "ok")).lower() not in ("ok", "success"):
            raise ConnectorError(f"data_gov_in: {str(body.get('message', 'error'))[:300]}")
        return [raw]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        body = json.loads(raw.content, parse_float=Decimal)
        extra = raw.ref.extra_dict()
        resource = self.resources[extra["resource"]]
        wanted = set(extra["fields"])
        fixed = parse_period(resource.fixed_period) if resource.fixed_period else None
        drafts: list[FactDraft] = []
        for i, record in enumerate(body.get("records") or []):
            if not isinstance(record, dict):
                continue
            period = fixed
            if resource.period_field:
                period = parse_period(record.get(resource.period_field, ""))
            if period is None:
                continue
            geo = raw.ref.geography
            state = ""
            if resource.state_field:
                state = str(record.get(resource.state_field, "")).strip()
                geo_found = state_geography(state)
                if geo_found is None:
                    continue  # unrecognised area name
                geo = geo_found
            context = ", ".join(
                str(record[f]).strip() for f in resource.label_fields if record.get(f)
            )
            label, start, end = period
            for vf in resource.value_fields:
                if vf.field not in wanted:
                    continue
                number = _number(record.get(vf.field))
                if number is None:
                    continue
                note = _SCALE_NOTES.get(vf.scale)
                text = ", ".join(p for p in (vf.label, context, state or geo, label) if p)
                drafts.append(
                    FactDraft(
                        label=f"{text} ({note})" if note else text,
                        value=number * vf.scale,
                        unit=vf.unit,
                        currency=vf.currency,
                        price_basis="nominal" if vf.currency else None,
                        period_label=label,
                        period_start=start,
                        period_end=end,
                        geography=geo,
                        series_id=f"{resource.resource_id}:{vf.field}:{context}"[:200],
                        extraction_path=json_pointer("records", i, vf.field),
                        source_url=raw.ref.human_url,
                        notes={
                            "scale": str(vf.scale),
                            "records_total": body.get("total"),
                            "records_returned": body.get("count"),
                        },
                    )
                )
        return drafts
