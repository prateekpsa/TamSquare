"""Adzuna job search: live job-ad counts and mean advertised salary for a phrase (tier C).

SeriesQuery.entity_id carries the job phrase (matched as an exact phrase, `what_phrase`);
the geography picks the Adzuna country site. Two facts per call: the number of live ads
(`count`) and the mean advertised annual salary in local currency (`mean`; Adzuna includes
its own salary predictions for ads without one). Both describe the day of retrieval and
are demand signals, not market sizes.

Credentials: ADZUNA_APP_ID and ADZUNA_APP_KEY, sent as query parameters `app_id` and
`app_key` (both redacted from stored URLs and snapshots).
"""

from __future__ import annotations

import json
import os
from datetime import date
from decimal import Decimal
from typing import Any

from apps.sources.connectors.base import (
    BaseConnector,
    FactDraft,
    MissingApiKey,
    RawResponse,
    SeriesQuery,
    SeriesRef,
    json_pointer,
)

API_ROOT = "https://api.adzuna.com/v1/api/jobs"
APP_ID_ENV = "ADZUNA_APP_ID"
MAX_PHRASE = 100

# ISO 3166-1 alpha-2 → (Adzuna country site, currency of advertised salaries).
COUNTRIES: dict[str, tuple[str, str]] = {
    "GB": ("gb", "GBP"), "US": ("us", "USD"), "AT": ("at", "EUR"), "AU": ("au", "AUD"),
    "BE": ("be", "EUR"), "BR": ("br", "BRL"), "CA": ("ca", "CAD"), "CH": ("ch", "CHF"),
    "DE": ("de", "EUR"), "ES": ("es", "EUR"), "FR": ("fr", "EUR"), "IN": ("in", "INR"),
    "IT": ("it", "EUR"), "MX": ("mx", "MXN"), "NL": ("nl", "EUR"), "NZ": ("nz", "NZD"),
    "PL": ("pl", "PLN"), "SG": ("sg", "SGD"), "ZA": ("za", "ZAR"),
}  # fmt: skip


class AdzunaConnector(BaseConnector):
    slug = "adzuna"
    default_tier = "C"

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        phrase = " ".join((query.entity_id or "").split())[:MAX_PHRASE]
        if not phrase or query.geography not in COUNTRIES:
            return []
        site, currency = COUNTRIES[query.geography]
        return [
            SeriesRef(
                source_slug=self.slug,
                dataset_external_id=f"jobs/{site}/search",
                dataset_title=f"Adzuna job search ({site})",
                url=f"{API_ROOT}/{site}/search/1",
                params=(
                    ("what_phrase", phrase),
                    ("results_per_page", "1"),
                    ("content-type", "application/json"),
                ),
                geography=query.geography,
                period_label="current",
                frequency="irregular",
                human_url=f"https://www.adzuna.{_domain(site)}/",
                extra=(("phrase", phrase), ("currency", currency)),
            )
        ]

    def _credentials(self) -> dict[str, str]:
        app_key = self.api_key() or ""
        app_id = os.environ.get(APP_ID_ENV, "")
        if not app_id:
            raise MissingApiKey(f"{self.slug}: set {APP_ID_ENV} in backend/.env")
        return {"app_id": app_id, "app_key": app_key}

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        raw = self._get(ref, secret_params=self._credentials())
        self._expect(raw, 200)
        return [raw]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        body = json.loads(raw.content, parse_float=Decimal)
        extra = raw.ref.extra_dict()
        phrase, currency = extra["phrase"], extra["currency"]
        retrieved = raw.snapshot.retrieved_at
        as_of = retrieved.date() if retrieved else date.today()
        geo = raw.ref.geography

        def draft(
            label: str,
            value: object,
            unit: str,
            measure: str,
            notes: dict[str, Any],
            currency: str | None = None,
        ) -> FactDraft:
            return FactDraft(
                label=f"{label}, Adzuna {geo}, {as_of.isoformat()}",
                value=Decimal(str(value)),
                unit=unit,
                period_label=as_of.isoformat(),
                period_start=as_of,
                period_end=as_of,
                geography=geo,
                series_id=f"adzuna:{geo}:{measure}:{phrase}"[:200],
                extraction_path=json_pointer(measure),
                source_url=raw.ref.human_url,
                currency=currency,
                price_basis="nominal" if currency else None,
                notes=notes,
            )

        drafts: list[FactDraft] = []
        if body.get("count") is not None:
            drafts.append(
                draft(
                    f'Live job ads matching "{phrase}"',
                    body["count"],
                    "count",
                    "count",
                    notes={"signal": "hiring demand (proxy)"},
                )
            )
        if body.get("mean") is not None and body.get("count"):
            drafts.append(
                draft(
                    f'Mean advertised annual salary ({currency}), job ads matching "{phrase}"',
                    body["mean"],
                    "money",
                    "mean",
                    currency=currency,
                    notes={"includes": "Adzuna salary predictions for ads without a salary"},
                )
            )
        return drafts


def _domain(site: str) -> str:
    return {"gb": "co.uk", "us": "com", "au": "com.au", "nz": "co.nz", "za": "co.za",
            "br": "com.br", "in": "in", "mx": "com.mx", "sg": "sg"}.get(site, site)  # fmt: skip
