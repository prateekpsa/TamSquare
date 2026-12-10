"""Save raw responses: redact, hash (SHA-256), store once per (source, hash) (AD-04)."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.sources.models import Dataset, DataSource, Frequency, RawSnapshot
from core.redaction import redact_bytes, redact_params, redact_url
from core.storage import get_storage

_EXTENSIONS = {
    "application/json": "json",
    "text/csv": "csv",
    "text/plain": "txt",
    "text/html": "html",
    "application/xml": "xml",
    "text/xml": "xml",
    "application/pdf": "pdf",
}


def _dataset(source: DataSource, external_id: str, title: str, frequency: str) -> Dataset:
    dataset, _ = Dataset.objects.get_or_create(
        source=source,
        external_id=external_id[:200],
        defaults={
            "title": title[:500],
            "frequency": frequency if frequency in Frequency.values else Frequency.IRREGULAR,
        },
    )
    return dataset


def save_snapshot(
    *,
    source: DataSource,
    dataset_external_id: str,
    dataset_title: str,
    frequency: str,
    url_redacted: str,
    params: dict[str, Any],
    http_status: int,
    content_type: str,
    content: bytes,
    extra_secrets: Iterable[str] = (),
) -> tuple[RawSnapshot, bytes]:
    """Returns the snapshot row and the stored (redacted) bytes.

    Some APIs echo the caller's key in the body (BEA does), so known secret values are
    scrubbed from the content before hashing and storing.
    """
    clean = redact_bytes(content, extra_secrets)
    sha = hashlib.sha256(clean).hexdigest()
    dataset = _dataset(source, dataset_external_id, dataset_title, frequency)
    existing = RawSnapshot.objects.filter(source=source, content_sha256=sha).first()
    if existing is not None:
        return existing, clean
    ext = _EXTENSIONS.get(content_type, "bin")
    key = f"snapshots/{source.slug}/{sha[:2]}/{sha}.{ext}"
    storage = get_storage()
    if not storage.exists(key):
        storage.put(key, clean)
    try:
        with transaction.atomic():
            snapshot = RawSnapshot.objects.create(
                source=source,
                dataset=dataset,
                request_url_redacted=redact_url(url_redacted)[:4096],
                request_params=redact_params(params),
                http_status=http_status,
                content_type=(content_type or "application/octet-stream")[:100],
                content_sha256=sha,
                byte_size=len(clean),
                storage_key=key,
                retrieved_at=timezone.now(),
            )
    except IntegrityError:
        snapshot = RawSnapshot.objects.get(source=source, content_sha256=sha)
    return snapshot, clean
