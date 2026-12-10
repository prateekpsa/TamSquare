"""OpenAlex works counts: research output on a topic, a signal for emerging niches (tier C).

SeriesQuery.entity_id carries the topic: either an OpenAlex topic ID (``T10966``) or a search
phrase matched against titles and abstracts. A two-letter geography restricts works to
those with an author at an institution in that country; WLD counts all works.
Counts are grouped by publication year over the five years up to the requested year.
OpenAlex has required an API key (``api_key`` query parameter) since February 2026.
"""

from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

from apps.sources.connectors.base import (
    BaseConnector,
    FactDraft,
    RawResponse,
    SeriesQuery,
    SeriesRef,
    annual_period,
    json_pointer,
)

API_URL = "https://api.openalex.org/works"
TOPIC_ID = re.compile(r"^T\d{3,6}$")
YEARS = 5
MAX_PHRASE = 200


def _search_filter(topic: str) -> tuple[str, str]:
    """Filter clause and a description; commas and quotes would break filter syntax."""
    if TOPIC_ID.match(topic):
        return f"topics.id:{topic}", f"OpenAlex topic {topic}"
    phrase = re.sub(r"[,\"|:]", " ", topic)
    phrase = " ".join(phrase.split())[:MAX_PHRASE]
    return f'title_and_abstract.search:"{phrase}"', f'"{phrase}" in title or abstract'


class OpenAlexConnector(BaseConnector):
    slug = "openalex"
    default_tier = "C"

    @staticmethod
    def latest_year() -> int:
        return date.today().year - 1  # the current year is still being indexed

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        topic = (query.entity_id or "").strip()
        if not topic:
            return []
        geo = query.geography
        if geo != "WLD" and not (len(geo) == 2 and geo.isalpha()):
            return []
        clause, description = _search_filter(topic)
        if clause.endswith(':""'):
            return []
        end = query.year or self.latest_year()
        filters = [clause, f"publication_year:{end - YEARS + 1}-{end}"]
        if geo != "WLD":
            filters.append(f"authorships.institutions.country_code:{geo}")
        return [
            SeriesRef(
                source_slug=self.slug,
                dataset_external_id="works/group_by/publication_year",
                dataset_title="OpenAlex works by publication year",
                url=API_URL,
                params=(("filter", ",".join(filters)), ("group_by", "publication_year")),
                geography=geo,
                period_label=f"{end - YEARS + 1}-{end}",
                human_url="https://openalex.org/works?" + urlencode({"filter": ",".join(filters)}),
                extra=(("description", description),),
            )
        ]

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        raw = self._get(ref, secret_params={"api_key": self.api_key() or ""})
        self._expect(raw, 200)
        return [raw]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        body = json.loads(raw.content, parse_float=Decimal)
        groups: list[dict[str, Any]] = body.get("group_by") or []
        description = raw.ref.extra_dict()["description"]
        where = "worldwide" if raw.ref.geography == "WLD" else f"authors in {raw.ref.geography}"
        drafts: list[FactDraft] = []
        for i, group in enumerate(groups):
            key = str(group.get("key", ""))
            if not key.isdigit() or group.get("count") is None:
                continue
            year = int(key)
            period, start, end = annual_period(year)
            drafts.append(
                FactDraft(
                    label=f"Research works published, {description}, {where}, {year}",
                    value=Decimal(str(group["count"])),
                    unit="count",
                    period_label=period,
                    period_start=start,
                    period_end=end,
                    geography=raw.ref.geography,
                    series_id=f"openalex:{raw.ref.params[0][1]}"[:200],
                    extraction_path=json_pointer("group_by", i, "count"),
                    source_url=raw.ref.human_url,
                    notes={"signal": "research activity (proxy), not market size"},
                )
            )
        return drafts
