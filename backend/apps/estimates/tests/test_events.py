"""SSE stream: Last-Event-ID resume and closing on completion (api_contracts.md §4.5)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.estimates import events
from apps.estimates.models import EstimateEvent, EstimateStatus
from apps.estimates.tests.helpers import completed_estimate

pytestmark = pytest.mark.django_db


def read(response: Any) -> str:
    return b"".join(response.streaming_content).decode()


def test_resume_after_last_event_id_and_close_on_completed(
    analyst: User, client_for: Callable[[User | None], APIClient]
) -> None:
    built = completed_estimate(analyst)
    first, *_ = EstimateEvent.objects.filter(estimate=built.estimate).order_by("id")
    response = client_for(analyst).get(
        f"/api/v1/estimates/{built.estimate.pk}/events", HTTP_LAST_EVENT_ID=str(first.id)
    )
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/event-stream")
    body = read(response)
    assert f"id: {first.id}\n" not in body
    assert "event: results_ready" in body
    assert body.rstrip().endswith('data: {"status":"completed"}')


def test_live_stream_closes_when_estimate_completes(
    analyst: User, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.ESTIMATE_EVENTS_PUBSUB = False  # poll the table instead of Redis
    monkeypatch.setattr(events, "POLL_SECONDS", 0.01)
    built = completed_estimate(analyst, status=EstimateStatus.RUNNING)
    stream = events.stream_sync(built.estimate.pk, 0)
    chunks = [next(stream), next(stream), next(stream)]  # retry, status_changed, results_ready
    assert b"results_ready" in chunks[-1]
    events.step_started(built.estimate, "write_report")
    events.set_status(built.estimate, EstimateStatus.COMPLETED)
    rest = b"".join(stream).decode()
    assert "event: step_started" in rest and rest.rstrip().endswith('"current_revision":1}')
    assert events.is_cancelled(built.estimate.pk) is False
