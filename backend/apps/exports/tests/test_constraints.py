"""Each export-file CHECK constraint rejects bad data (database_schema.md §3.6)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.exports.models import ExportFile
from tests.factories import EstimateFactory

pytestmark = pytest.mark.django_db


def _export(**fields: Any) -> ExportFile:
    estimate = EstimateFactory.create()
    values: dict[str, Any] = {
        "revision": 1,
        "format": "xlsx",
        "status": "queued",
        "requested_by": estimate.created_by,
        "expires_at": timezone.now() + timedelta(days=7),
        **fields,
    }
    return ExportFile.objects.create(estimate=estimate, **values)


@pytest.mark.parametrize(
    ("fields", "constraint"),
    [
        ({"format": "docx"}, "exportfile_format_valid"),
        ({"status": "deleted"}, "exportfile_status_valid"),
        ({"status": "ready", "storage_key": None}, "exportfile_ready_has_key"),
    ],
)
def test_exportfile_constraints_reject_bad_rows(fields: dict[str, Any], constraint: str) -> None:
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        _export(**fields)


def test_valid_export_saves() -> None:
    assert _export(format="prov_json", status="ready", storage_key="exports/a.json").pk
    assert _export(format="pdf").storage_key is None
