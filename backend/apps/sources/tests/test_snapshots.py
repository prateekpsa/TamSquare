"""save_snapshot: redact, hash, store once per (source, SHA-256) (AD-04, security.md §5)."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterator
from typing import Any

import pytest

from apps.sources.models import Dataset, RawSnapshot
from apps.sources.snapshots import save_snapshot
from core.redaction import REDACTED, reset_secret_cache
from core.storage import get_storage
from tests.factories import DataSourceFactory

pytestmark = pytest.mark.django_db

EXTRA_SECRET = "extra-secret-0123456789"
ENV_SECRET = "env-secret-abcdefghijk"


@pytest.fixture(autouse=True)
def env_secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("SNAPSHOT_TEST_API_KEY", ENV_SECRET)
    reset_secret_cache()
    yield
    monkeypatch.delenv("SNAPSHOT_TEST_API_KEY")
    reset_secret_cache()


def _save(source: Any, content: bytes, **overrides: Any) -> tuple[RawSnapshot, bytes]:
    kwargs: dict[str, Any] = {
        "source": source,
        "dataset_external_id": "cbp/2023",
        "dataset_title": "County Business Patterns 2023",
        "frequency": "A",
        "url_redacted": "https://api.example.org/data?get=ESTAB",
        "params": {"get": "ESTAB"},
        "http_status": 200,
        "content_type": "application/json",
        "content": content,
    }
    kwargs.update(overrides)
    return save_snapshot(**kwargs)


def _unique_body(*parts: str) -> bytes:
    return f'{{"id": "{uuid.uuid4()}", "values": [{", ".join(parts)}]}}'.encode()


def test_hash_and_stored_bytes_are_of_the_redacted_content() -> None:
    source = DataSourceFactory.create()
    raw = _unique_body(f'"{EXTRA_SECRET}"', f'"{ENV_SECRET}"', '"42"')
    snapshot, clean = _save(source, raw, extra_secrets=[EXTRA_SECRET])

    assert EXTRA_SECRET.encode() not in clean and ENV_SECRET.encode() not in clean
    assert clean.count(REDACTED.encode()) == 2 and b'"42"' in clean
    assert snapshot.content_sha256 == hashlib.sha256(clean).hexdigest()
    assert snapshot.content_sha256 != hashlib.sha256(raw).hexdigest()
    assert snapshot.byte_size == len(clean)
    stored = get_storage().get(snapshot.storage_key)
    assert stored == clean
    assert EXTRA_SECRET.encode() not in stored and ENV_SECRET.encode() not in stored


def test_storage_key_format_and_extension_by_content_type() -> None:
    source = DataSourceFactory.create(slug="snap_keys")
    snapshot, clean = _save(source, _unique_body('"1"'))
    sha = hashlib.sha256(clean).hexdigest()
    assert snapshot.storage_key == f"snapshots/snap_keys/{sha[:2]}/{sha}.json"

    csv, _ = _save(source, b"a,b\n" + uuid.uuid4().bytes.hex().encode(), content_type="text/csv")
    assert csv.storage_key.startswith("snapshots/snap_keys/") and csv.storage_key.endswith(".csv")

    other, _ = _save(source, _unique_body('"2"'), content_type="")
    assert other.storage_key.endswith(".bin")
    assert other.content_type == "application/octet-stream"


def test_same_content_is_stored_once_per_source() -> None:
    source = DataSourceFactory.create()
    body = _unique_body('"7"')
    first, _ = _save(source, body)
    again, clean = _save(source, body, url_redacted="https://api.example.org/other")
    assert again.pk == first.pk
    assert again.request_url_redacted == first.request_url_redacted  # the first one is kept
    assert RawSnapshot.objects.filter(source=source).count() == 1

    # Bytes that differ only in a secret redact to the same content: still one snapshot.
    with_secret = body.replace(b'"7"', f'"7", "{EXTRA_SECRET}"'.encode())
    other_secret = body.replace(b'"7"', b'"7", "another-secret-987654"')
    a, _ = _save(source, with_secret, extra_secrets=[EXTRA_SECRET])
    b, _ = _save(source, other_secret, extra_secrets=["another-secret-987654"])
    assert a.pk == b.pk and a.pk != first.pk

    # Another source with the same bytes gets its own row (dedupe is per source).
    elsewhere, _ = _save(DataSourceFactory.create(), body)
    assert elsewhere.pk != first.pk and elsewhere.content_sha256 == first.content_sha256 == (
        hashlib.sha256(clean).hexdigest()
    )


def test_concurrent_insert_returns_the_row_that_won() -> None:
    """A worker that checked before another committed hits the unique constraint."""
    source = DataSourceFactory.create()
    body = _unique_body('"race"')
    winner, _ = _save(source, body)
    with pytest.MonkeyPatch.context() as mp:
        # Make the pre-check miss, as it would if the other worker had not committed yet.
        mp.setattr(RawSnapshot.objects, "filter", lambda **_: RawSnapshot.objects.none())
        loser, clean = _save(source, body)
    assert loser.pk == winner.pk
    assert clean == get_storage().get(winner.storage_key)
    assert RawSnapshot.objects.filter(source=source).count() == 1  # still one row


def test_secrets_are_removed_from_url_and_params() -> None:
    source = DataSourceFactory.create()
    snapshot, _ = _save(
        source,
        _unique_body('"3"'),
        url_redacted=f"https://user:pw@api.example.org/data?get=ESTAB&key={EXTRA_SECRET}&n=1",
        params={"get": "ESTAB", "key": EXTRA_SECRET, "UserID": "abc", "api_key": "x", "n": "1"},
    )
    url = snapshot.request_url_redacted
    assert EXTRA_SECRET not in url and "pw@" not in url
    assert f"key={REDACTED}" in url and "get=ESTAB" in url and "n=1" in url
    assert snapshot.request_params == {
        "get": "ESTAB",
        "key": REDACTED,
        "UserID": REDACTED,
        "api_key": REDACTED,
        "n": "1",
    }

    # A known secret value is removed from the URL even under an innocent-looking name.
    leaky, _ = _save(
        source,
        _unique_body('"4"'),
        url_redacted=f"https://api.example.org/data?q={ENV_SECRET}",
    )
    assert ENV_SECRET not in leaky.request_url_redacted


def test_dataset_is_created_once_and_unknown_frequency_is_irregular() -> None:
    source = DataSourceFactory.create()
    a, _ = _save(source, _unique_body('"5"'), dataset_external_id="d/1", frequency="weekly")
    b, _ = _save(source, _unique_body('"6"'), dataset_external_id="d/1", dataset_title="New")
    assert a.dataset_id == b.dataset_id
    dataset = Dataset.objects.get(snapshots=a)
    assert dataset.frequency == "irregular" and dataset.title == "County Business Patterns 2023"
