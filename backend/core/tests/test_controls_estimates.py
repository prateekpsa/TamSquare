"""Estimate concurrency limit, edit audit values and safe 500s (security.md §9, §10, §11)."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.views import MeView
from apps.audit.models import AuditEvent
from apps.estimates import services
from apps.estimates.models import Estimate, EstimateStatus
from apps.estimates.tests.helpers import completed_estimate, patch_background
from tests.factories import EstimateFactory
from tests.fixtures import csrf_token

pytestmark = pytest.mark.django_db

QUESTION = {"question": "TAM for veterinary practice software in the US, 2026"}


def _create(client: APIClient) -> Any:
    token = csrf_token(client)
    return client.post("/api/v1/estimates", QUESTION, format="json", HTTP_X_CSRFTOKEN=token)


def test_fourth_active_estimate_is_refused_with_429(
    analyst: User,
    client_for: Callable[[User | None], APIClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patch_background(monkeypatch)
    for state in (
        EstimateStatus.QUEUED,
        EstimateStatus.RUNNING,
        EstimateStatus.AWAITING_CONFIRMATION,
    ):
        EstimateFactory.create(created_by=analyst, status=state)
    EstimateFactory.create(created_by=analyst, status=EstimateStatus.CANCELLED)
    client = client_for(analyst)

    refused = _create(client)
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "rate_limited"
    assert int(refused["Retry-After"]) > 0
    assert Estimate.objects.filter(created_by=analyst).count() == 4

    Estimate.objects.filter(created_by=analyst, status=EstimateStatus.RUNNING).update(
        status=EstimateStatus.CANCELLED
    )
    assert _create(client).status_code == 202


def test_limit_is_per_user_and_configurable(
    make_user: Callable[..., User], monkeypatch: pytest.MonkeyPatch, settings: Any
) -> None:
    patch_background(monkeypatch)
    settings.MAX_ACTIVE_ESTIMATES_PER_USER = 1
    first, second = make_user("analyst"), make_user("analyst")
    services.create_estimate(user=first, question=QUESTION["question"])
    with pytest.raises(services.TooManyActiveEstimates):
        services.create_estimate(user=first, question=QUESTION["question"])
    services.create_estimate(user=second, question=QUESTION["question"])


def test_assumption_edit_audit_keeps_old_and_new_values(
    analyst: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_background(monkeypatch)
    monkeypatch.setattr(services, "recalculate", lambda estimate, **_: estimate)
    built = completed_estimate(analyst)
    old_base = built.share.value_base
    services.update_assumption(
        estimate=built.estimate,
        assumption=built.share,
        expected_version=built.share.version,
        low=Decimal("10"),
        base=Decimal("20"),
        high=Decimal("30"),
        rationale="Audit test.",
        user=analyst,
    )
    event = AuditEvent.objects.get(action="assumption.updated", object_id=str(built.share.pk))
    assert Decimal(event.data["old"]["base"]) == old_base
    assert Decimal(event.data["new"]["base"]) == Decimal("20")


def test_unhandled_error_returns_envelope_without_detail(
    analyst: User,
    client_for: Callable[[User | None], APIClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(self: Any, request: Any) -> Any:
        raise RuntimeError("password=hunter2 in /srv/app/secret.py line 7")

    monkeypatch.setattr(MeView, "get", boom)
    response = client_for(analyst).get("/api/v1/auth/me")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    body = response.content.decode()
    assert "hunter2" not in body and "Traceback" not in body and "secret.py" not in body
