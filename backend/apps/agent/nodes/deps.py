"""Adapters to modules owned by other workstreams (Phase 2 contracts 2–4).

Nodes call these through the module (`deps.ingest_series(...)`), so tests can monkeypatch any
one of them without touching the graph:

    set_status / step_started / step_finished / publish / is_cancelled   apps.estimates.events
    available_connectors / ingest_series                                 apps.sources
    gather_evidence                                                      apps.evidence.pipeline
    run_calculation                                                      apps.calc.pipeline
    validate_narrative                    apps.agent.citation_validator
    store_narrative                       apps.estimates.narrative
"""

from __future__ import annotations

from typing import Any

from apps.agent.llm.schemas import NarrativeDraft
from apps.estimates import events
from apps.estimates.models import Estimate
from apps.ledger.models import Fact
from apps.sources.connectors.base import SeriesQuery

# --- events (Contract 3) --------------------------------------------------------------------


def set_status(estimate: Estimate, status: str, *, error_code: str | None = None) -> None:
    events.set_status(estimate, status, error_code=error_code)


def step_started(estimate: Estimate, step: str) -> None:
    events.step_started(estimate, step)


def step_finished(
    estimate: Estimate, step: str, *, status: str, detail: dict[str, Any] | None
) -> None:
    events.step_finished(estimate, step, status=status, detail=detail)


def publish(estimate_id: str, event_type: str, data: dict[str, Any]) -> int:
    return events.publish(estimate_id, event_type, data)


def is_cancelled(estimate_id: str) -> bool:
    return events.is_cancelled(estimate_id)


# --- official sources -------------------------------------------------------------------------


def available_connectors() -> set[str]:
    from apps.sources.models import DataSource
    from apps.sources.registry import CONNECTORS

    # A disabled source (admin switch, or a licence block in the seed) is not planned for.
    disabled = set(DataSource.objects.filter(enabled=False).values_list("slug", flat=True))
    return set(CONNECTORS) - disabled


def ingest_series(slug: str, query: SeriesQuery) -> list[Fact]:
    from apps.sources.ingest import ingest

    return list(ingest(slug, query).facts)


# --- evidence (Contract 2) -------------------------------------------------------------------


def gather_evidence(
    *, estimate: Estimate, requests: list[dict[str, Any]], max_pages: int
) -> list[Fact]:
    """requests: EvidenceRequest fields (topic, figure_types, geography, year) as dicts."""
    from apps.evidence.pipeline import EvidenceRequest
    from apps.evidence.pipeline import gather_evidence as gather

    built = [
        EvidenceRequest(
            topic=str(r["topic"]),
            figure_types=tuple(r["figure_types"]),
            geography=r.get("geography"),
            year=r.get("year"),
        )
        for r in requests
    ]
    return list(gather(estimate=estimate, requests=built, max_pages=max_pages))


# --- calculation (Contract 4) ------------------------------------------------------------------


def run_calculation(estimate: Estimate) -> Any:
    """apps.calc.pipeline.CalculationOutcome: .revision, .results (measure → result), .problems.
    Raises apps.calc.triangulate.InsufficientEvidence when no method can set a central value."""
    from apps.calc.pipeline import run_calculation as run

    return run(estimate)


# --- narrative ------------------------------------------------------------------------------


def validate_narrative(estimate: Estimate, revision: int, draft: NarrativeDraft) -> list[str]:
    from apps.agent.citation_validator import validate_narrative as validate

    return validate(estimate, revision, draft)


def store_narrative(
    estimate: Estimate, revision: int, draft: NarrativeDraft, *, model_name: str
) -> None:
    """Validates again, stores (validated=True) and publishes `narrative_ready`."""
    from apps.estimates.narrative import store_narrative as store

    store(estimate, revision, draft, model_name=model_name)
