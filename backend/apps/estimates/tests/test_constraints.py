from __future__ import annotations

import pytest
from django.db import IntegrityError, transaction

from apps.estimates.models import Estimate
from tests.factories import EstimateFactory, UserFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("fields", "constraint"),
    [
        ({"question": "too short"}, "estimate_question_length"),
        ({"question": "x" * 2001}, "estimate_question_length"),
        ({"status": "invented"}, "estimate_status_valid"),
        ({"target_year": 1999}, "estimate_target_year_range"),
        ({"status": "failed"}, "estimate_failed_has_error_code"),
        ({"status": "completed"}, "estimate_completed_has_time"),
    ],
)
def test_estimate_checks(fields: dict[str, object], constraint: str) -> None:
    owner = UserFactory.create(role="analyst")
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        Estimate.objects.create(
            created_by=owner, **{"question": "A valid market question here", **fields}
        )


def test_valid_estimate_saves() -> None:
    assert EstimateFactory.create().current_revision == 0
