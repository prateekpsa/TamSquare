"""Fetch a series and record its facts: connector → snapshot → FactDraft → ledger Fact.

Every fact recorded here is `api_field`: it points at its raw snapshot and the JSON pointer of
the value inside it, so it can be re-checked against the stored response at any time.
`IngestResult.citations` holds the connector's citation for each series that produced facts;
the ledger computes the same citation per fact at read time (connectors.citations.cite_fact).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from django.utils import timezone

from apps.ledger.models import ExtractionMethod, Fact
from apps.ledger.services import NewFact, create_fact
from apps.sources.connectors.base import (
    BaseConnector,
    Citation,
    FactDraft,
    RawResponse,
    SeriesQuery,
)
from apps.sources.models import DataSource
from apps.sources.registry import get_connector
from apps.taxonomy.models import IndustryCode
from core.decimal_utils import quantize
from core.logging import get_logger
from core.storage import get_storage

log = get_logger(__name__)


class DisabledSource(Exception):
    pass


@dataclass
class IngestResult:
    facts: list[Fact] = field(default_factory=list)
    created: int = 0
    snapshots: int = 0
    citations: list[Citation] = field(default_factory=list)


def _industry_code(system: str | None, code: str | None) -> IndustryCode | None:
    if not system or not code:
        return None
    return IndustryCode.objects.filter(system__slug=system, code=code).first()


def resolve_pointer(document: Any, pointer: str) -> Any:
    """RFC 6901 JSON pointer lookup."""
    current = document
    for token in pointer.split("/")[1:]:
        token = token.replace("~1", "/").replace("~0", "~")
        current = current[int(token)] if isinstance(current, list) else current[token]
    return current


def _record(connector: BaseConnector, raw: RawResponse, draft: FactDraft) -> tuple[Fact, bool]:
    source: DataSource = connector.source
    # Guard: the value at the pointer, times the declared scale, must equal the draft value.
    stored = resolve_pointer(json.loads(raw.content, parse_float=Decimal), draft.extraction_path)
    scale = Decimal(str(draft.notes.get("scale", "1")))
    if Decimal(str(stored).replace(",", "")) * scale != draft.value:
        raise ValueError(f"{source.slug}: value at {draft.extraction_path} does not match draft")
    return create_fact(
        NewFact(
            label=draft.label,
            value=draft.value,
            unit=draft.unit,
            currency=draft.currency,
            price_basis=draft.price_basis,
            period_label=draft.period_label,
            period_start=draft.period_start,
            period_end=draft.period_end,
            geography=draft.geography,
            industry_code=_industry_code(draft.industry_system, draft.industry_code),
            source=source,
            dataset=raw.snapshot.dataset,
            series_id=draft.series_id,
            snapshot=raw.snapshot,
            extraction_method=ExtractionMethod.API_FIELD,
            extraction_path=draft.extraction_path,
            source_url=draft.source_url,
            tier=connector.default_tier or source.default_tier,
            release_date=draft.release_date,
            retrieved_at=raw.snapshot.retrieved_at or timezone.now(),
        )
    )


def ingest(slug: str, query: SeriesQuery, connector: BaseConnector | None = None) -> IngestResult:
    connector = connector or get_connector(slug)
    if not connector.source.enabled:
        raise DisabledSource(f"source {slug!r} is disabled")
    result = IngestResult()
    for ref in connector.discover(query):
        recorded = False
        for raw in connector.fetch(ref):
            result.snapshots += 1
            for draft in connector.normalise(raw):
                fact, created = _record(connector, raw, draft)
                result.facts.append(fact)
                result.created += int(created)
                recorded = True
        if recorded:
            result.citations.append(connector.cite(ref))
    log.info(
        "ingest_done",
        source=slug,
        facts=len(result.facts),
        created=result.created,
        snapshots=result.snapshots,
    )
    return result


# Unit scales sources publish in ($1,000s, ₹ lakhs, millions, ₹ crore, $ billions).
KNOWN_SCALES = (
    Decimal(1),
    Decimal(1000),
    Decimal(100_000),
    Decimal(10**6),
    Decimal(10_000_000),
    Decimal(10**9),
)


def verify_fact(fact: Fact) -> bool:
    """Re-read the stored snapshot: hash intact, and the value at the pointer (in one of the
    published unit scales) equals the fact's value."""
    if fact.snapshot is None or fact.extraction_path is None:
        return False
    data = get_storage().get(fact.snapshot.storage_key)
    if hashlib.sha256(data).hexdigest() != fact.snapshot.content_sha256:
        return False
    stored = Decimal(
        str(resolve_pointer(json.loads(data, parse_float=Decimal), fact.extraction_path)).replace(
            ",", ""
        )
    )
    # Facts are stored with 6 decimals (ledger.services quantizes on create).
    return any(quantize(stored * scale) == fact.value for scale in KNOWN_SCALES)
