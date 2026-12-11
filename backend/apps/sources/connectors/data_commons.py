"""Google Data Commons v2 observations: statistical variables for a place.

Data Commons aggregates many publishers; each observation's facet carries the original
source URL, which becomes the fact's `source_url`.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

from apps.sources.connectors.base import (
    BaseConnector,
    CitationSubject,
    FactDraft,
    RawResponse,
    SeriesQuery,
    SeriesRef,
    json_pointer,
)
from apps.sources.connectors.census_common import STATE_FIPS

API_URL = "https://api.datacommons.org/v2/observation"
HUMAN_URL = "https://datacommons.org/browser/"
DEFAULT_VARIABLES = ("Count_Person", "Count_Household")

_COUNTRY_ISO3 = {"US": "USA", "IN": "IND", "GB": "GBR", "DE": "DEU", "FR": "FRA", "IT": "ITA",
                 "ES": "ESP", "NL": "NLD", "IE": "IRL", "CA": "CAN", "AU": "AUS", "JP": "JPN",
                 "CN": "CHN", "BR": "BRA", "SG": "SGP", "AE": "ARE"}  # fmt: skip

_UNITS = {"USDollar": ("money", "USD"), "INR": ("money", "INR"), "Euro": ("money", "EUR")}


def place_dcid(geography: str) -> str | None:
    if geography == "WLD":
        return "Earth"
    if geography.startswith("US-") and geography[3:] in STATE_FIPS:
        return f"geoId/{STATE_FIPS[geography[3:]]}"
    iso3 = _COUNTRY_ISO3.get(geography)
    return f"country/{iso3}" if iso3 else None


def _period(text: str) -> tuple[str, date, date]:
    parts = [int(p) for p in text.split("-")]
    if len(parts) == 1:
        return text, date(parts[0], 1, 1), date(parts[0], 12, 31)
    if len(parts) == 2:
        year, month = parts
        last = date(year + (month == 12), month % 12 + 1, 1) - date.resolution
        return text, date(year, month, 1), last
    return text, date(*parts), date(*parts)


class DataCommonsConnector(BaseConnector):
    slug = "data_commons"

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        entity = place_dcid(query.geography)
        if entity is None:
            return []
        variables = query.measures or DEFAULT_VARIABLES
        params: list[tuple[str, str]] = [("date", str(query.year) if query.year else "LATEST")]
        params += [("variable.dcids", v) for v in variables]
        params += [("entity.dcids", entity)]
        params += [("select", s) for s in ("entity", "variable", "value", "date", "facet")]
        return [
            SeriesRef(
                source_slug=self.slug,
                dataset_external_id="v2/observation",
                dataset_title="Data Commons observations",
                url=API_URL,
                params=tuple(params),
                geography=query.geography,
                period_label=str(query.year) if query.year else "latest",
                frequency="irregular",
                human_url=HUMAN_URL + entity,
                extra=(("entity", entity),),
            )
        ]

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        raw = self._get(ref, secret_params={"key": self.api_key() or ""})
        self._expect(raw, 200)
        return [raw]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        body = json.loads(raw.content, parse_float=Decimal)
        facets: dict[str, dict[str, Any]] = body.get("facets", {})
        drafts = []
        for variable, by_var in body.get("byVariable", {}).items():
            for entity, by_entity in by_var.get("byEntity", {}).items():
                ordered = by_entity.get("orderedFacets") or []
                if not ordered:
                    continue
                facet = ordered[0]  # Data Commons ranks the preferred source first
                meta = facets.get(facet["facetId"], {})
                unit, currency = _UNITS.get(meta.get("unit", ""), ("count", None))
                if variable.startswith("Count_Person"):
                    unit = "persons"
                for j, obs in enumerate(facet.get("observations", [])):
                    period, start, end = _period(str(obs["date"]))
                    drafts.append(
                        FactDraft(
                            label=f"{variable}, {entity}, {period}",
                            value=Decimal(str(obs["value"])),
                            unit=unit,
                            currency=currency,
                            price_basis="nominal" if currency else None,
                            period_label=period,
                            period_start=start,
                            period_end=end,
                            geography=raw.ref.geography,
                            series_id=f"{variable}@{meta.get('importName', facet['facetId'])}",
                            extraction_path=json_pointer(
                                "byVariable",
                                variable,
                                "byEntity",
                                entity,
                                "orderedFacets",
                                0,
                                "observations",
                                j,
                                "value",
                            ),
                            source_url=meta.get("provenanceUrl") or raw.ref.human_url,
                            notes={"facet": meta},
                        )
                    )
        return drafts

    def citation_publisher(self, subject: CitationSubject) -> str:
        return f"Data Commons ({self.source.publisher})"

    def citation_title(self, subject: CitationSubject) -> str:
        return "Data Commons statistical variable observations"

    def citation_details(self, subject: CitationSubject) -> list[str]:
        details = []
        if subject.series_id:
            variable, _, import_name = subject.series_id.partition("@")
            details.append(f"statistical variable {variable}")
            if import_name:
                details.append(f"Data Commons import {import_name}")
        place = subject.extra.get("entity")
        details.append(f"place {place}" if place else f"geography {subject.geography}")
        details.append(f"date {subject.period_label}")
        # A fact's URL is the original publisher's page (the facet's provenance URL).
        return details
