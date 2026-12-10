"""Health checks at the site root (api_contracts.md §9). No component detail is exposed."""

from __future__ import annotations

from django.core.cache import cache
from django.db import connection
from django.http import HttpRequest, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from core.logging import get_logger

log = get_logger(__name__)


@never_cache
@require_GET
def health_live(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "ok"})


@never_cache
@require_GET
def health_ready(request: HttpRequest) -> JsonResponse:
    checks: dict[str, bool] = {}
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        checks["database"] = True
    except Exception:
        checks["database"] = False
    try:
        cache.set("health:ready", "1", timeout=5)
        checks["cache"] = cache.get("health:ready") == "1"
    except Exception:
        checks["cache"] = False
    ready = all(checks.values())
    if not ready:
        log.warning("health_not_ready", **checks)
    return JsonResponse({"status": "ok" if ready else "unavailable"}, status=200 if ready else 503)
