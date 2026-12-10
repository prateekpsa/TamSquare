"""GLEIF LEI API: counts of legal entities that hold a Legal Entity Identifier (tier B, no key).

- By geography: active entities with an issued LEI whose legal address is in a country
  (ISO 3166-1) or region (ISO 3166-2).
- By entity (SeriesQuery.entity_id = an LEI): the number of direct and ultimate child
  entities with LEIs, a proxy for group size.

Counts come from `meta.pagination.total` with a one-record page, dated by the golden-copy
publish date the API reports. LEI coverage is incomplete (mostly entities that trade
financial instruments), so the counts are lower bounds, not business populations.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal

from apps.sources.connectors.base import (
    BaseConnector,
    FactDraft,
    RawResponse,
    SeriesQuery,
    SeriesRef,
    json_pointer,
)

API_ROOT = "https://api.gleif.org/api/v1"
HUMAN_URL = "https://search.gleif.org/"
LEI_PATTERN = re.compile(r"^[A-Z0-9]{18}[0-9]{2}$")
CHILD_MEASURES = {
    "direct_children": "Direct child entities with an LEI",
    "ultimate_children": "Ultimate child entities with an LEI",
}


class GLEIFConnector(BaseConnector):
    slug = "gleif"
    default_tier = "B"

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        if query.entity_id:
            lei = query.entity_id.strip().upper()
            if not LEI_PATTERN.match(lei):
                return []
            wanted = [m for m in (query.measures or tuple(CHILD_MEASURES)) if m in CHILD_MEASURES]
            return [self._children_ref(lei, m, query.geography) for m in wanted]
        geo = query.geography
        if len(geo) == 2 and geo.isalpha():
            geo_filter = ("filter[entity.legalAddress.country]", geo)
        elif re.match(r"^[A-Z]{2}-[A-Z0-9]{1,3}$", geo):
            geo_filter = ("filter[entity.legalAddress.region]", geo)
        else:
            return []
        return [
            SeriesRef(
                source_slug=self.slug,
                dataset_external_id="lei-records/active",
                dataset_title="GLEIF LEI records: active entities with an issued LEI",
                url=f"{API_ROOT}/lei-records",
                params=(
                    geo_filter,
                    ("filter[entity.status]", "ACTIVE"),
                    ("filter[registration.status]", "ISSUED"),
                    ("page[size]", "1"),
                ),
                geography=geo,
                period_label="current",
                frequency="irregular",
                human_url=HUMAN_URL,
                extra=(
                    ("label", f"Active legal entities with an issued LEI, legal address {geo}"),
                ),
            )
        ]

    def _children_ref(self, lei: str, measure: str, geography: str) -> SeriesRef:
        relation = measure.replace("_", "-")
        return SeriesRef(
            source_slug=self.slug,
            dataset_external_id=f"lei-records/{relation}",
            dataset_title=f"GLEIF LEI records: {relation}",
            url=f"{API_ROOT}/lei-records/{lei}/{relation}",
            params=(("page[size]", "1"),),
            geography=geography,
            period_label="current",
            frequency="irregular",
            human_url=f"https://search.gleif.org/#/record/{lei}",
            extra=(("label", f"{CHILD_MEASURES[measure]}, parent LEI {lei}"), ("lei", lei)),
        )

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        raw = self._get(ref)
        if raw.http_status == 404:
            return []  # unknown LEI, or no relationship records
        self._expect(raw, 200)
        return [raw]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        body = json.loads(raw.content, parse_float=Decimal)
        meta = body.get("meta") or {}
        total = (meta.get("pagination") or {}).get("total")
        if total is None:
            return []
        published = (meta.get("goldenCopy") or {}).get("publishDate")
        as_of = (
            datetime.fromisoformat(published.replace("Z", "+00:00")).date()
            if published
            else (raw.snapshot.retrieved_at.date() if raw.snapshot.retrieved_at else date.today())
        )
        label = raw.ref.extra_dict()["label"]
        return [
            FactDraft(
                label=f"{label}, as of {as_of.isoformat()} (GLEIF golden copy)",
                value=Decimal(str(total)),
                unit="count",
                period_label=as_of.isoformat(),
                period_start=as_of,
                period_end=as_of,
                geography=raw.ref.geography,
                series_id=raw.ref.dataset_external_id,
                extraction_path=json_pointer("meta", "pagination", "total"),
                source_url=raw.ref.human_url,
                release_date=as_of,
                notes={"coverage": "entities with an LEI only"},
            )
        ]
