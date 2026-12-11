"""Connector interface (architecture.md §4.4).

    discover(query)  -> list[SeriesRef]   what to fetch for a question (no network)
    fetch(ref)       -> list[RawResponse] HTTP via core.http, rate-limited, snapshot saved
    normalise(raw)   -> list[FactDraft]   pure parsing; every draft points into its snapshot
    cite(ref)        -> Citation          human-readable citation (dataset, series, period,
                                          publisher, URL, access date, licence/attribution)

`cite_fact(fact)` builds the same citation for a recorded ledger fact; the fact drawer API
and the exports compute it at read time through `apps.sources.connectors.citations`.

Connectors know nothing about estimates. Keys are added to requests inside `fetch` only and
never appear in SeriesRef, snapshots, logs or facts.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import cached_property
from typing import TYPE_CHECKING, Any, ClassVar
from urllib.parse import urlsplit

from apps.sources.models import DataSource, RawSnapshot
from core.http import SourceHttpClient
from core.ratelimit import Limits

if TYPE_CHECKING:
    from apps.ledger.models import Fact


class ConnectorError(Exception):
    """A source could not answer (bad status, unexpected payload). Message is key-free."""


class MissingApiKey(ConnectorError):
    pass


@dataclass(frozen=True)
class SeriesQuery:
    """What the agent wants: one geography, optionally one industry code and year."""

    geography: str  # ISO 3166-1 alpha-2, ISO 3166-2, or WLD
    industry_system: str | None = None  # e.g. "naics_2022"
    industry_code: str | None = None  # e.g. "541940"
    year: int | None = None  # None = latest available
    measures: tuple[str, ...] = ()  # connector-specific measure names; empty = defaults
    entity_id: str | None = None  # e.g. SEC CIK, for company-level sources


@dataclass(frozen=True)
class SeriesRef:
    source_slug: str
    dataset_external_id: str
    dataset_title: str
    url: str  # endpoint, without credentials
    params: tuple[tuple[str, str], ...]  # non-secret parameters
    geography: str
    period_label: str
    frequency: str = "A"
    industry_system: str | None = None
    industry_code: str | None = None
    method: str = "GET"
    json_body: tuple[tuple[str, Any], ...] | None = None
    human_url: str = ""  # page a person can open
    extra: tuple[tuple[str, Any], ...] = ()  # connector-specific context for normalise()

    def extra_dict(self) -> dict[str, Any]:
        return dict(self.extra)


@dataclass
class RawResponse:
    ref: SeriesRef
    snapshot: RawSnapshot
    content: bytes  # the redacted bytes that were stored
    http_status: int
    page: int = 1

    def json(self) -> Any:
        import json

        return json.loads(self.content)


@dataclass
class FactDraft:
    label: str
    value: Decimal
    unit: str  # FactUnit value
    period_label: str
    period_start: date
    period_end: date
    geography: str
    series_id: str
    extraction_path: str  # JSON pointer into the snapshot
    source_url: str
    currency: str | None = None
    price_basis: str | None = None
    industry_system: str | None = None
    industry_code: str | None = None
    release_date: date | None = None
    notes: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Citation:
    text: str
    url: str


@dataclass(frozen=True)
class CitationSubject:
    """What a citation names: a series before it is fetched, or a recorded fact."""

    dataset_id: str  # Dataset.external_id / SeriesRef.dataset_external_id
    dataset_title: str
    period_label: str
    geography: str
    url: str  # page a person can open
    accessed: date | None = None
    series_id: str = ""  # facts only
    label: str = ""  # facts only
    industry_code: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)  # SeriesRef.extra, refs only

    @classmethod
    def for_ref(cls, ref: SeriesRef, accessed: date | None = None) -> CitationSubject:
        return cls(
            dataset_id=ref.dataset_external_id,
            dataset_title=ref.dataset_title,
            period_label=ref.period_label,
            geography=ref.geography,
            url=ref.human_url or ref.url,
            accessed=accessed,
            industry_code=ref.industry_code,
            extra=ref.extra_dict(),
        )

    @classmethod
    def for_fact(cls, fact: Fact) -> CitationSubject:
        return cls(
            dataset_id=fact.dataset.external_id if fact.dataset else "",
            dataset_title=fact.dataset.title if fact.dataset else "",
            period_label=fact.period_label,
            geography=fact.geography,
            url=fact.source_url,
            accessed=fact.retrieved_at.date() if fact.retrieved_at else None,
            series_id=fact.series_id,
            label=fact.label,
        )


def sentence(text: str) -> str:
    """`text` ending in exactly one full stop (empty stays empty)."""
    text = text.strip()
    return text if not text or text.endswith((".", "?", "!")) else f"{text}."


def licence_sentence(source: DataSource) -> str:
    if not source.licence_name:
        return ""
    terms = f"; terms at {source.licence_url}" if source.licence_url else ""
    return sentence(f"Licence: {source.licence_name}{terms}")


def annual_period(year: int) -> tuple[str, date, date]:
    return str(year), date(year, 1, 1), date(year, 12, 31)


def indian_fiscal_period(label: str) -> tuple[str, date, date]:
    """'2022-23' → 1 Apr 2022 – 31 Mar 2023."""
    start_year = int(label.split("-")[0])
    return label, date(start_year, 4, 1), date(start_year + 1, 3, 31)


def json_pointer(*parts: object) -> str:
    """RFC 6901 pointer, e.g. json_pointer(1, 0) -> '/1/0'."""
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in parts)


class BaseConnector(ABC):
    slug: ClassVar[str]
    default_tier: ClassVar[str] = "A"
    extra_hosts: ClassVar[frozenset[str]] = frozenset()

    def __init__(self, source: DataSource | None = None, client: SourceHttpClient | None = None):
        self._source = source
        self._client = client

    # --- configuration --------------------------------------------------------------
    @cached_property
    def source(self) -> DataSource:
        if self._source is not None:
            return self._source
        return DataSource.objects.get(slug=self.slug)

    @property
    def client(self) -> SourceHttpClient:
        if self._client is None:
            host = (urlsplit(self.source.base_url).hostname or "").lower()
            self._client = SourceHttpClient(
                slug=self.slug,
                allowed_hosts=frozenset({host, *self.extra_hosts}),
                limits=Limits(
                    per_second=self.source.rate_limit_per_second,
                    per_day=self.source.rate_limit_per_day,
                ),
                cache_responses=True,  # still off unless SOURCE_RESPONSE_CACHE_TTL_SECONDS > 0
            )
        return self._client

    def api_key(self, required: bool = True) -> str | None:
        name = self.source.api_key_env_var
        value = os.environ.get(name, "") if name else ""
        if required and not value:
            raise MissingApiKey(f"{self.slug}: set {name} in backend/.env")
        return value or None

    # --- interface ----------------------------------------------------------------------
    @abstractmethod
    def discover(self, query: SeriesQuery) -> list[SeriesRef]: ...

    @abstractmethod
    def fetch(self, ref: SeriesRef) -> list[RawResponse]: ...

    @abstractmethod
    def normalise(self, raw: RawResponse) -> list[FactDraft]: ...

    def cite(self, ref: SeriesRef, accessed: date | None = None) -> Citation:
        """Citation for a series; `accessed` defaults to today (the day it is fetched)."""
        return self.citation(CitationSubject.for_ref(ref, accessed or date.today()))

    def cite_fact(self, fact: Fact) -> Citation:
        """Citation for a fact this connector recorded (access date = retrieval date)."""
        return self.citation(CitationSubject.for_fact(fact))

    # --- citation parts: connectors override these ----------------------------------------
    def citation_publisher(self, subject: CitationSubject) -> str:
        return self.source.publisher

    def citation_title(self, subject: CitationSubject) -> str:
        return subject.dataset_title or subject.label or self.source.name

    def citation_details(self, subject: CitationSubject) -> list[str]:
        """Identifiers a reader needs to find the figure again (dataset, series, period)."""
        details = []
        if subject.dataset_id:
            details.append(f"dataset {subject.dataset_id}")
        if subject.series_id:
            details.append(f"series {subject.series_id}")
        details.append(f"geography {subject.geography}")
        details.append(f"period {subject.period_label}")
        return details

    def citation_attribution(self) -> str:
        return self.source.attribution_text

    def citation(self, subject: CitationSubject) -> Citation:
        """Publisher. Title. Details. Available at <url> (accessed <date>). Attribution. Licence."""
        parts = [
            sentence(self.citation_publisher(subject)),
            sentence(self.citation_title(subject)),
            sentence("; ".join(d for d in self.citation_details(subject) if d)),
        ]
        if subject.url:
            when = f" (accessed {subject.accessed.isoformat()})" if subject.accessed else ""
            parts.append(f"Available at {subject.url}{when}.")
        parts.append(sentence(self.citation_attribution()))
        parts.append(licence_sentence(self.source))
        text = " ".join(p for p in parts if p)
        return Citation(text=text, url=subject.url)

    # --- helpers --------------------------------------------------------------------------
    def _get(
        self,
        ref: SeriesRef,
        *,
        secret_params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        extra_params: dict[str, str] | None = None,
        page: int = 1,
    ) -> RawResponse:
        from apps.sources.snapshots import save_snapshot

        params = [*ref.params, *(extra_params or {}).items(), *(secret_params or {}).items()]
        secrets = [v for v in (secret_params or {}).values() if v] + [
            v for k, v in (headers or {}).items() if k.lower() != "accept" and v
        ]
        if ref.method == "POST":
            body = dict(ref.json_body or ())
            body.update(secret_params or {})
            response = self.client.post(ref.url, json=body, headers=headers)
            params_for_record: dict[str, Any] = {k: v for k, v in (ref.json_body or ())}
        else:
            response = self.client.get(ref.url, params=params, headers=headers)
            params_for_record = dict([*ref.params, *(extra_params or {}).items()])
        snapshot, content = save_snapshot(
            source=self.source,
            dataset_external_id=ref.dataset_external_id,
            dataset_title=ref.dataset_title,
            frequency=ref.frequency,
            url_redacted=response.url_redacted,
            params=params_for_record,
            http_status=response.status_code,
            content_type=response.content_type,
            content=response.content,
            extra_secrets=secrets,
        )
        return RawResponse(
            ref=ref, snapshot=snapshot, content=content, http_status=response.status_code, page=page
        )

    @staticmethod
    def _expect(raw: RawResponse, *ok: int) -> None:
        if raw.http_status not in (ok or (200,)):
            raise ConnectorError(
                f"{raw.ref.source_slug}: HTTP {raw.http_status} for {raw.ref.dataset_external_id}"
            )
