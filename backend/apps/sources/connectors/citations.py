"""Citations for ledger facts, computed at read time (the fact drawer API and exports).

A fact recorded by a connector is cited by that connector's `cite_fact` (dataset, series,
period, publisher, URL, access date, licence and attribution). Facts with no connector
(published-report figures, web quotes, manual entries) get a citation built from the report
or the source row. Computing at read time means a corrected licence or attribution text on a
DataSource reaches every fact without rewriting the ledger.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from apps.sources.connectors.base import Citation, ConnectorError, licence_sentence, sentence
from apps.sources.registry import CONNECTORS

if TYPE_CHECKING:
    from apps.ledger.models import Fact, PublishedReport


def _available(url: str, fact: Fact) -> str:
    if not url:
        return ""
    accessed = f" (accessed {fact.retrieved_at.date().isoformat()})" if fact.retrieved_at else ""
    return f"Available at {url}{accessed}."


def _report_citation(fact: Fact, report: PublishedReport) -> Citation:
    published = report.publication_date.isoformat() if report.publication_date else "n.d."
    page = f"; {fact.page_ref}" if fact.page_ref else ""
    method = "method disclosed" if report.method_disclosed else "method not disclosed"
    parts = [
        sentence(report.publisher),
        sentence(f"{report.title} ({published}{page})"),
        sentence(f"Quoted figure: {fact.label}; {method}"),
        _available(report.url, fact),
    ]
    return Citation(text=" ".join(p for p in parts if p), url=report.url)


def _generic_citation(fact: Fact) -> Citation:
    source = fact.source
    parts = [
        sentence(source.publisher),
        sentence(fact.label),
        sentence(f"Period {fact.period_label}; geography {fact.geography}"),
        _available(fact.source_url, fact),
        sentence(source.attribution_text),
        licence_sentence(source),
    ]
    return Citation(text=" ".join(p for p in parts if p), url=fact.source_url)


def cite_fact(fact: Fact) -> Citation:
    """Human-readable citation for any fact. Select `source`, `dataset` and `report`."""
    if fact.report is not None:
        return _report_citation(fact, fact.report)
    connector_cls = CONNECTORS.get(fact.source.slug)
    if connector_cls is None:
        return _generic_citation(fact)
    try:
        return connector_cls(source=fact.source).cite_fact(fact)
    except (ConnectorError, ValueError, KeyError, IndexError):
        # An unexpected series ID shape must not hide the fact: fall back to the basics.
        return _generic_citation(fact)
