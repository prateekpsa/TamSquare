"""Fact provenance as in api_contracts.md §5.1."""

from __future__ import annotations

from typing import Any

from apps.ledger.models import Fact
from apps.sources.connectors.citations import cite_fact
from core.decimal_utils import to_api


def fact_payload(fact: Fact) -> dict[str, Any]:
    code = fact.industry_code
    snapshot = fact.snapshot
    report = fact.report
    citation = cite_fact(fact)
    return {
        "id": str(fact.id),
        "label": fact.label,
        "value": to_api(fact.value),
        "unit": fact.unit,
        "currency": fact.currency,
        "price_basis": fact.price_basis,
        "period": {
            "label": fact.period_label,
            "start": fact.period_start.isoformat(),
            "end": fact.period_end.isoformat(),
        },
        "geography": fact.geography,
        "industry_code": (
            {"system": code.system.slug, "code": code.code, "title": code.title} if code else None
        ),
        "tier": fact.tier,
        "source": {
            "slug": fact.source.slug,
            "name": fact.source.name,
            "publisher": fact.source.publisher,
            "licence_name": fact.source.licence_name,
            "attribution_text": fact.source.attribution_text,
        },
        "dataset": (
            {"external_id": fact.dataset.external_id, "title": fact.dataset.title}
            if fact.dataset
            else None
        ),
        "series_id": fact.series_id,
        "source_url": fact.source_url,
        "citation": {"text": citation.text, "url": citation.url},
        "extraction": {
            "method": fact.extraction_method,
            "path": fact.extraction_path,
            "quote": fact.quote,
            "page_ref": fact.page_ref,
        },
        "release_date": fact.release_date.isoformat() if fact.release_date else None,
        "retrieved_at": fact.retrieved_at.isoformat().replace("+00:00", "Z"),
        "snapshot": (
            {
                "id": str(snapshot.id),
                "content_sha256": snapshot.content_sha256,
                "retrieved_at": snapshot.retrieved_at.isoformat().replace("+00:00", "Z"),
            }
            if snapshot
            else None
        ),
        "report": (
            {
                "id": str(report.id),
                "publisher": report.publisher,
                "title": report.title,
                "publication_date": (
                    report.publication_date.isoformat() if report.publication_date else None
                ),
                "url": report.url,
                "method_disclosed": report.method_disclosed,
            }
            if report
            else None
        ),
        "status": fact.status,
        "superseded_by": str(fact.superseded_by_id) if fact.superseded_by_id else None,
    }
