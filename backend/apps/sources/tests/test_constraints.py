"""Each sources CHECK and UNIQUE constraint rejects bad data (database_schema.md §3.3)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from django.db import IntegrityError, transaction

from apps.sources.models import Dataset
from tests.factories import DataSourceFactory, SnapshotFactory

pytestmark = pytest.mark.django_db


def _dataset(**fields: Any) -> Dataset:
    source = fields.pop("source", None) or DataSourceFactory.create()
    return Dataset.objects.create(
        source=source, **{"external_id": "cbp/2023", "title": "CBP", "frequency": "A", **fields}
    )


def _duplicate_slug() -> None:
    for _ in range(2):  # the factory's get_or_create would hide the duplicate
        DataSourceFactory.build(slug="dup").save()


def _duplicate_snapshot() -> None:
    first = SnapshotFactory.create()
    SnapshotFactory.create(source=first.source, content_sha256=first.content_sha256)


CASES: list[tuple[str, Callable[[], object]]] = [
    ("slug", _duplicate_slug),
    ("datasource_tier_valid", lambda: DataSourceFactory.create(default_tier="E")),
    ("datasource_health_valid", lambda: DataSourceFactory.create(last_health_status="broken")),
    ("dataset_frequency_valid", lambda: _dataset(frequency="W")),
    ("dataset_source_ext_uniq", lambda: _dataset(source=_dataset().source)),
    ("snapshot_size_ok", lambda: SnapshotFactory.create(byte_size=-1)),
    ("snapshot_source_sha_uniq", _duplicate_snapshot),
    ("snapshot_sha256_hex", lambda: SnapshotFactory.create(content_sha256="ab" * 31)),
    ("snapshot_sha256_hex", lambda: SnapshotFactory.create(content_sha256="AB" * 32)),
    ("snapshot_sha256_hex", lambda: SnapshotFactory.create(content_sha256="zz" * 32)),
]


@pytest.mark.parametrize(("constraint", "build"), CASES)
def test_sources_constraints_reject_bad_rows(constraint: str, build: Callable[[], object]) -> None:
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        build()


def test_valid_rows_save() -> None:
    assert _dataset(frequency="irregular").frequency == "irregular"
    assert len(SnapshotFactory.create().content_sha256) == 64
