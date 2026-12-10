"""PDF export via WeasyPrint from templates/exports/report.html.

WeasyPrint needs the GTK/Pango runtime; on machines without it the import fails, and the API
answers 503 `dependency_unavailable` instead of queuing a job that cannot succeed.
"""

from __future__ import annotations

import contextlib
import functools
import io
from typing import Any

from django.template.loader import render_to_string

from apps.exports.builders import ExportData
from core.exceptions import DependencyUnavailable
from core.logging import get_logger

log = get_logger(__name__)


class PdfUnavailable(DependencyUnavailable):
    default_detail = "PDF export is unavailable on this server. Try Excel or lineage JSON."


@functools.cache
def _weasyprint() -> Any:
    try:
        with contextlib.redirect_stdout(io.StringIO()):  # WeasyPrint prints a banner on failure
            import weasyprint
    except (ImportError, OSError) as exc:
        log.warning("weasyprint_unavailable", error=type(exc).__name__)
        return None
    return weasyprint


def require_pdf() -> None:
    if _weasyprint() is None:
        raise PdfUnavailable()


def render_report_html(data: ExportData) -> str:
    return render_to_string("exports/report.html", {"d": data, "e": data.estimate})


def build_pdf(data: ExportData) -> bytes:
    weasyprint = _weasyprint()
    if weasyprint is None:
        raise PdfUnavailable()
    # base_url=None and no url_fetcher access: the template has no external resources.
    pdf: bytes = weasyprint.HTML(string=render_report_html(data), base_url=None).write_pdf(
        url_fetcher=_no_fetch
    )
    return pdf


def _no_fetch(url: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
    raise ValueError("external resources are not loaded in exports")
