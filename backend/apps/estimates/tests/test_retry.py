"""POST /estimates/{id}/retry (api_contracts.md §4.7a): states, permissions, cap, audit, events."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Generator
from typing import Any, cast

import pytest
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.estimates import events, services
from apps.estimates.models import (
    Estimate,
    EstimateEvent,
    EstimateStatus,
    EstimateStep,
    StepName,
    StepStatus,
)
from apps.estimates.tests.helpers import SPEC, completed_estimate, patch_background
from tests.factories import EstimateFactory
from tests.fixtures import csrf_token

pytestmark = pytest.mark.django_db

Client = Callable[[User | None], APIClient]


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    return patch_background(monkeypatch)


def failed_estimate(owner: User, *, confidentiality: str = "internal", **kwargs: Any) -> Estimate:
    estimate = EstimateFactory.create(
        created_by=owner,
        confidentiality=confidentiality,
        status=EstimateStatus.FAILED,
        error_code=kwargs.pop("error_code", "dependency_unavailable"),
        spec=dict(SPEC),
        **kwargs,
    )
    events.publish(estimate.pk, "failed", {"status": "failed", "error_code": estimate.error_code})
    return estimate


def retry(client: APIClient, estimate: Estimate, **headers: Any) -> Any:
    # Tests run inside a transaction: run the after-commit hooks (the queue call) here.
    with TestCase.captureOnCommitCallbacks(execute=True):
        return client.post(
            f"/api/v1/estimates/{estimate.pk}/retry",
            None,
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token(client),
            **headers,
        )


def test_retry_success(analyst: User, client_for: Client, queued: list[tuple[str, str]]) -> None:
    estimate = failed_estimate(analyst)
    response = retry(client_for(analyst), estimate)

    assert response.status_code == 202
    body = response.json()
    assert body["id"] == str(estimate.pk)
    assert body["status"] == "queued"
    assert body["events_url"] == f"/api/v1/estimates/{estimate.pk}/events"
    estimate.refresh_from_db()
    assert estimate.status == EstimateStatus.QUEUED
    assert estimate.error_code is None
    assert queued == [("retry_estimate", str(estimate.pk))]


def test_retry_publishes_events_for_sse_clients(
    analyst: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    estimate = failed_estimate(analyst)
    retry(client_for(analyst), estimate)

    stored = list(
        EstimateEvent.objects.filter(estimate=estimate)
        .order_by("id")
        .values_list("event_type", "data")
    )
    assert [t for t, _ in stored] == ["failed", "retried", "status_changed"]
    assert stored[1][1] == {"attempt": 1, "previous_error_code": "dependency_unavailable"}
    assert stored[2][1] == {"status": "queued"}


def test_sse_replay_passes_old_failure_and_follows_the_retry(
    analyst: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    """A client that reloads mid-retry replays from id 0: the old `failed` must not close it."""
    estimate = failed_estimate(analyst)
    retry(client_for(analyst), estimate)
    # The estimate is active again, so the stream stays open: read the stored part only.
    chunks = cast("Generator[bytes]", events.stream_sync(estimate.pk, 0))
    seen: list[bytes] = []
    for chunk in chunks:
        seen.append(chunk)
        if b"event: status_changed" in chunk and b'"queued"' in chunk:
            break
    chunks.close()
    text = b"".join(seen).decode()
    assert text.index("event: failed") < text.index("event: retried")
    assert text.index("event: retried") < text.index("event: status_changed")


def test_stream_still_closes_after_failure_when_not_retried(analyst: User) -> None:
    estimate = failed_estimate(analyst)
    output = b"".join(events.stream_sync(estimate.pk, 0)).decode()
    assert "event: failed" in output


@pytest.mark.parametrize(
    "status",
    [
        EstimateStatus.QUEUED,
        EstimateStatus.PARSING,
        EstimateStatus.AWAITING_CONFIRMATION,
        EstimateStatus.RUNNING,
        EstimateStatus.COMPLETED,
        EstimateStatus.CANCELLED,
    ],
)
def test_retry_requires_failed_status(
    analyst: User, client_for: Client, queued: list[tuple[str, str]], status: str
) -> None:
    estimate = EstimateFactory.create(
        created_by=analyst,
        status=status,
        completed_at=timezone.now() if status == EstimateStatus.COMPLETED else None,
    )
    response = retry(client_for(analyst), estimate)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"
    assert queued == []
    assert not AuditEvent.objects.filter(action="estimate.retried").exists()


def test_other_users_confidential_estimate_is_404(
    analyst: User,
    make_user: Callable[..., User],
    client_for: Client,
    queued: list[tuple[str, str]],
) -> None:
    estimate = failed_estimate(analyst, confidentiality="confidential")
    other = make_user("analyst")
    response = retry(client_for(other), estimate)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    estimate.refresh_from_db()
    assert estimate.status == EstimateStatus.FAILED
    assert queued == []


def test_other_analyst_on_shared_estimate_is_403(
    analyst: User,
    make_user: Callable[..., User],
    client_for: Client,
    queued: list[tuple[str, str]],
) -> None:
    estimate = failed_estimate(analyst)
    response = retry(client_for(make_user("analyst")), estimate)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"
    assert queued == []


def test_viewer_is_403(analyst: User, viewer: User, client_for: Client) -> None:
    estimate = failed_estimate(analyst)
    response = retry(client_for(viewer), estimate)
    assert response.status_code == 403


def test_unknown_estimate_is_404(analyst: User, client_for: Client) -> None:
    client = client_for(analyst)
    response = client.post(
        f"/api/v1/estimates/{uuid.uuid4()}/retry",
        None,
        format="json",
        HTTP_X_CSRFTOKEN=csrf_token(client),
    )
    assert response.status_code == 404


def test_anonymous_is_401(analyst: User, client_for: Client) -> None:
    estimate = failed_estimate(analyst)
    client = client_for(None)
    response = client.post(f"/api/v1/estimates/{estimate.pk}/retry", None, format="json")
    assert response.status_code == 401


def test_admin_may_retry_any_estimate(
    analyst: User, admin_user: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    estimate = failed_estimate(analyst, confidentiality="confidential")
    response = retry(client_for(admin_user), estimate)

    assert response.status_code == 202
    estimate.refresh_from_db()
    assert estimate.status == EstimateStatus.QUEUED
    audit = AuditEvent.objects.get(action="estimate.retried")
    assert audit.actor_id == admin_user.pk


def test_confidentiality_and_owner_are_preserved(
    analyst: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    estimate = failed_estimate(analyst, confidentiality="confidential")
    before = (estimate.confidentiality, estimate.created_by_id, estimate.question, estimate.spec)
    retry(client_for(analyst), estimate)

    estimate.refresh_from_db()
    assert (
        estimate.confidentiality,
        estimate.created_by_id,
        estimate.question,
        estimate.spec,
    ) == before
    assert estimate.confidentiality == "confidential"


def test_audit_event_records_actor_estimate_and_previous_reason(
    analyst: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    estimate = failed_estimate(analyst, error_code="rate_limited")
    retry(client_for(analyst), estimate)

    audit = AuditEvent.objects.get(action="estimate.retried")
    assert audit.actor_id == analyst.pk
    assert audit.object_type == "estimate"
    assert audit.object_id == str(estimate.pk)
    assert audit.data == {"attempt": 1, "previous_error_code": "rate_limited"}


@pytest.mark.parametrize(
    ("steps", "expected"),
    [
        ([], EstimateStatus.QUEUED),
        ([StepName.PARSE_QUESTION], EstimateStatus.QUEUED),
        ([StepName.PARSE_QUESTION, StepName.MAP_CODES], EstimateStatus.PARSING),
        (
            [StepName.PARSE_QUESTION, StepName.MAP_CODES, StepName.AWAIT_CONFIRMATION],
            EstimateStatus.RUNNING,
        ),
        (
            [
                StepName.PARSE_QUESTION,
                StepName.MAP_CODES,
                StepName.AWAIT_CONFIRMATION,
                StepName.PLAN_METHODS,
                StepName.FETCH_OFFICIAL,
            ],
            EstimateStatus.RUNNING,
        ),
    ],
)
def test_status_after_retry_matches_how_far_the_run_got(
    analyst: User,
    client_for: Client,
    queued: list[tuple[str, str]],
    steps: list[str],
    expected: str,
) -> None:
    estimate = failed_estimate(analyst)
    for step in steps:
        EstimateStep.objects.create(estimate=estimate, step=step, status=StepStatus.SUCCEEDED)
    retry(client_for(analyst), estimate)

    estimate.refresh_from_db()
    assert estimate.status == expected


def test_retry_cap(
    analyst: User,
    client_for: Client,
    queued: list[tuple[str, str]],
    settings: Any,
) -> None:
    settings.MAX_ESTIMATE_RETRIES = 2
    estimate = failed_estimate(analyst)
    client = client_for(analyst)
    for attempt in (1, 2):
        assert retry(client, estimate).status_code == 202
        Estimate.objects.filter(pk=estimate.pk).update(status="failed", error_code="internal_error")
        assert services.retry_count(estimate) == attempt

    response = retry(client, estimate)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "retry_limit_reached"
    assert len(queued) == 2
    assert AuditEvent.objects.filter(action="estimate.retried").count() == 2
    estimate.refresh_from_db()
    assert estimate.status == EstimateStatus.FAILED


def test_detail_reports_retry_count_and_cap(
    analyst: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    estimate = failed_estimate(analyst)
    client = client_for(analyst)
    body = client.get(f"/api/v1/estimates/{estimate.pk}").json()
    assert (body["retry_count"], body["max_retries"]) == (0, 3)

    retry(client, estimate)
    Estimate.objects.filter(pk=estimate.pk).update(status="failed", error_code="internal_error")
    body = client.get(f"/api/v1/estimates/{estimate.pk}").json()
    assert body["retry_count"] == 1


def test_idempotency_key_repeats_return_the_first_response(
    analyst: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    estimate = failed_estimate(analyst)
    client = client_for(analyst)
    key = str(uuid.uuid4())
    first = retry(client, estimate, HTTP_IDEMPOTENCY_KEY=key)
    # Even if it failed again meanwhile, the repeat must not start another run.
    Estimate.objects.filter(pk=estimate.pk).update(status="failed", error_code="internal_error")
    second = retry(client, estimate, HTTP_IDEMPOTENCY_KEY=key)

    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()
    assert len(queued) == 1
    assert services.retry_count(estimate) == 1
    assert AuditEvent.objects.filter(action="estimate.retried").count() == 1


def test_idempotency_key_must_be_a_uuid(analyst: User, client_for: Client) -> None:
    estimate = failed_estimate(analyst)
    response = retry(client_for(analyst), estimate, HTTP_IDEMPOTENCY_KEY="not-a-uuid")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"


def test_second_retry_without_key_is_a_conflict(
    analyst: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    """The estimate is active after the first call, so a double click cannot start two runs."""
    estimate = failed_estimate(analyst)
    client = client_for(analyst)
    assert retry(client, estimate).status_code == 202
    again = retry(client, estimate)
    assert again.status_code == 409
    assert len(queued) == 1


def test_idempotency_key_is_not_shared_between_users(
    analyst: User, admin_user: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    estimate = failed_estimate(analyst)
    key = str(uuid.uuid4())
    assert retry(client_for(analyst), estimate, HTTP_IDEMPOTENCY_KEY=key).status_code == 202
    Estimate.objects.filter(pk=estimate.pk).update(status="failed", error_code="internal_error")
    assert retry(client_for(admin_user), estimate, HTTP_IDEMPOTENCY_KEY=key).status_code == 202
    assert len(queued) == 2


def test_retry_is_throttled_like_creates(
    analyst: User,
    client_for: Client,
    queued: list[tuple[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from django.core.cache import cache
    from rest_framework.settings import api_settings
    from rest_framework.throttling import ScopedRateThrottle

    cache.clear()
    rates: dict[str, Any] = {**api_settings.DEFAULT_THROTTLE_RATES, "estimate_create": "1/hour"}
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", rates)
    client = client_for(analyst)
    assert retry(client, failed_estimate(analyst)).status_code == 202
    throttled = retry(client, failed_estimate(analyst))
    assert throttled.status_code == 429
    assert throttled.json()["error"]["code"] == "rate_limited"


def test_active_limit_applies(
    analyst: User, client_for: Client, queued: list[tuple[str, str]], settings: Any
) -> None:
    settings.MAX_ACTIVE_ESTIMATES_PER_USER = 1
    EstimateFactory.create(created_by=analyst, status=EstimateStatus.RUNNING)
    estimate = failed_estimate(analyst)
    response = retry(client_for(analyst), estimate)
    assert response.status_code == 429
    assert queued == []
    estimate.refresh_from_db()
    assert estimate.status == EstimateStatus.FAILED


def test_completed_helper_estimate_is_not_retryable(
    analyst: User, client_for: Client, queued: list[tuple[str, str]]
) -> None:
    built = completed_estimate(analyst)
    assert retry(client_for(analyst), built.estimate).status_code == 409
