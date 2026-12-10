"""Request ID, access log, body size limit and security headers."""

from __future__ import annotations

import time
from collections.abc import Callable

import structlog
from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse

from core.exceptions import PayloadTooLarge, error_body
from core.logging import get_logger
from core.request_context import parse_request_id, set_request_id

log = get_logger("tamsquare.request")

GetResponse = Callable[[HttpRequest], HttpResponse]


class RequestIDMiddleware:
    """Gives every request an ID (X-Request-ID), binds it to logs and writes an access log line."""

    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request_id = parse_request_id(request.headers.get("X-Request-ID"))
        set_request_id(request_id)
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        try:
            response = self.get_response(request)
        finally:
            set_request_id(None)
        response["X-Request-ID"] = request_id
        user = getattr(request, "user", None)
        log.info(
            "request",
            method=request.method,
            path=request.path,  # path only: query strings can carry user input
            status=response.status_code,
            latency_ms=round((time.perf_counter() - started) * 1000, 1),
            user_id=str(user.pk) if user is not None and user.is_authenticated else None,
        )
        structlog.contextvars.clear_contextvars()
        return response


class BodySizeLimitMiddleware:
    """Rejects bodies over DATA_UPLOAD_MAX_MEMORY_SIZE before any parser reads them.

    DRF's JSON parser reads the stream directly, which bypasses Django's own limit, so this
    check (and core.parsers.LimitedJSONParser for chunked bodies) enforces it (security.md §9).
    """

    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        limit = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
        raw_length = request.META.get("CONTENT_LENGTH") or "0"
        try:
            length = int(raw_length)
        except ValueError:
            length = 0
        if limit is not None and length > limit:
            return JsonResponse(
                error_body("payload_too_large", str(PayloadTooLarge.default_detail)), status=413
            )
        return self.get_response(request)


class SecurityHeadersMiddleware:
    """Content-Security-Policy and Permissions-Policy (security.md §8).

    Django's SecurityMiddleware covers HSTS, nosniff and Referrer-Policy.
    """

    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        response.setdefault("Content-Security-Policy", settings.CONTENT_SECURITY_POLICY)
        response.setdefault("Permissions-Policy", settings.PERMISSIONS_POLICY)
        response.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        return response
