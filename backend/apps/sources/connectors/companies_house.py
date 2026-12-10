"""Companies House advanced company search: counts of active UK companies by SIC code (tier B).

The count is the `hits` total of /advanced-search/companies for `company_status=active` and
one or more UK SIC 2007 subclasses (five digits). A four-digit class is expanded to its
subclasses from the taxonomy tables (or `<class>0` when none are loaded). Companies list up
to four SIC codes each, so a company can count in several industries; dormant and
non-trading companies are included. The register is live: the fact is dated the day the
response was retrieved.

Authentication is HTTP Basic with the API key as user name and an empty password, sent in
the Authorization header only.
"""

from __future__ import annotations

import base64
import json
from datetime import date
from decimal import Decimal

from apps.sources.connectors.base import (
    BaseConnector,
    FactDraft,
    RawResponse,
    SeriesQuery,
    SeriesRef,
    json_pointer,
)

API_URL = "https://api.company-information.service.gov.uk/advanced-search/companies"
HUMAN_URL = "https://find-and-update.company-information.service.gov.uk/advanced-search"
UK_GEOGRAPHIES = frozenset({"GB", "UK"})


def sic_subclasses(code: str) -> list[str]:
    if len(code) == 5:
        return [code]
    from apps.taxonomy.models import IndustryCode

    children = list(
        IndustryCode.objects.filter(
            system__slug="uk_sic_2007", code__startswith=code, code__regex=r"^\d{5}$"
        )
        .order_by("code")
        .values_list("code", flat=True)
    )
    return children or [f"{code}0"]


class CompaniesHouseConnector(BaseConnector):
    slug = "companies_house"
    default_tier = "B"

    def discover(self, query: SeriesQuery) -> list[SeriesRef]:
        if query.geography not in UK_GEOGRAPHIES:
            return []
        if query.industry_system not in (None, "uk_sic_2007") or not query.industry_code:
            return []
        code = query.industry_code.replace(".", "")
        if not code.isdigit() or len(code) not in (4, 5):
            return []
        codes = sic_subclasses(code)
        return [
            SeriesRef(
                source_slug=self.slug,
                dataset_external_id=f"advanced-search/active/{code}",
                dataset_title="Companies House register: active companies by SIC code",
                url=API_URL,
                params=(
                    ("sic_codes", ",".join(codes)),
                    ("company_status", "active"),
                    ("size", "1"),
                ),
                geography="GB",
                period_label="current",
                frequency="irregular",
                industry_system="uk_sic_2007",
                industry_code=code,
                human_url=HUMAN_URL,
                extra=(("codes", tuple(codes)),),
            )
        ]

    def _headers(self) -> dict[str, str]:
        token = base64.b64encode(f"{self.api_key()}:".encode()).decode()
        return {"Authorization": f"Basic {token}"}

    def fetch(self, ref: SeriesRef) -> list[RawResponse]:
        raw = self._get(ref, headers=self._headers())
        if raw.http_status == 404:
            return []  # Companies House answers 404 when no company matches
        self._expect(raw, 200)
        return [raw]

    def normalise(self, raw: RawResponse) -> list[FactDraft]:
        body = json.loads(raw.content, parse_float=Decimal)
        hits = body.get("hits")
        if hits is None:
            return []
        retrieved = raw.snapshot.retrieved_at
        as_of = retrieved.date() if retrieved else date.today()
        codes = ", ".join(raw.ref.extra_dict()["codes"])
        return [
            FactDraft(
                label=(
                    f"Active UK companies registered with SIC {codes}, "
                    f"Companies House register, {as_of.isoformat()}"
                ),
                value=Decimal(str(hits)),
                unit="count",
                period_label=as_of.isoformat(),
                period_start=as_of,
                period_end=as_of,
                geography="GB",
                series_id=f"active_companies:sic={codes}"[:200],
                extraction_path=json_pointer("hits"),
                source_url=raw.ref.human_url,
                industry_system="uk_sic_2007",
                industry_code=raw.ref.industry_code,
                notes={"includes": "dormant and non-trading companies; multi-SIC companies"},
            )
        ]
