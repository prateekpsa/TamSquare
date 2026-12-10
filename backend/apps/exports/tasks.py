"""Celery job that builds an export file and stores it (architecture.md §4.9)."""

from __future__ import annotations

from collections.abc import Callable

from celery import shared_task
from django.db import transaction

from apps.exports.builders import ExportData, collect
from apps.exports.models import ExportFile, ExportFormat, ExportStatus
from core.logging import get_logger
from core.storage import get_storage

log = get_logger(__name__)

EXTENSIONS: dict[str, str] = {
    ExportFormat.XLSX: "xlsx",
    ExportFormat.PDF: "pdf",
    ExportFormat.PROV_JSON: "json",
}


def _builder(fmt: str) -> Callable[[ExportData], bytes]:
    if fmt == ExportFormat.XLSX:
        from apps.exports.builders.xlsx import build_xlsx

        return build_xlsx
    if fmt == ExportFormat.PDF:
        from apps.exports.builders.pdf import build_pdf

        return build_pdf
    from apps.exports.builders.prov_json import build_prov_json

    return build_prov_json


@shared_task(name="exports.build_export")
def build_export(export_id: str) -> None:
    with transaction.atomic():
        export = (
            ExportFile.objects.select_for_update()
            .select_related("estimate")
            .filter(pk=export_id, status=ExportStatus.QUEUED)
            .first()
        )
        if export is None:
            return
        export.status = ExportStatus.RUNNING
        export.save(update_fields=["status", "updated_at"])
    try:
        data = _builder(export.format)(collect(export.estimate, export.revision))
        key = f"exports/{export.estimate_id}/{export.pk}.{EXTENSIONS[export.format]}"
        get_storage().put(key, data)
    except Exception:
        log.exception("export_failed", export=export_id, format=export.format)
        ExportFile.objects.filter(pk=export.pk).update(status=ExportStatus.FAILED)
        return
    export.status = ExportStatus.READY
    export.storage_key = key
    export.byte_size = len(data)
    export.save(update_fields=["status", "storage_key", "byte_size", "updated_at"])
