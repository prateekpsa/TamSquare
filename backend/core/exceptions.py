"""Error envelope and the DRF exception handler (api_contracts.md §1.2, security.md §9).

Every error leaves the API as:

    {"error": {"code": "...", "message": "...", "details": {...}, "request_id": "..."}}

No stack traces, SQL, file paths or internal IDs are ever returned; the detail goes to the
server log with the request ID.
"""

from __future__ import annotations

from typing import Any

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import RequestDataTooBig
from django.db import IntegrityError
from django.http import Http404, HttpRequest, JsonResponse
from rest_framework import exceptions, status
from rest_framework.response import Response

from core.logging import get_logger
from core.request_context import get_request_id

log = get_logger(__name__)


class ApiError(exceptions.APIException):
    """Base for TamSquare-specific API errors with a stable `code`."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    default_code = "validation_error"
    default_detail = "The request is invalid."


class InvalidState(ApiError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "invalid_state"
    default_detail = "This action is not allowed in the current state."


class Duplicate(ApiError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "duplicate"
    default_detail = "A record with these values already exists."


class VersionMismatch(ApiError):
    status_code = status.HTTP_412_PRECONDITION_FAILED
    default_code = "version_mismatch"
    default_detail = "The record has changed since you loaded it."


class PayloadTooLarge(ApiError):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_code = "payload_too_large"
    default_detail = "The request body is larger than 64 KB."


class UnprocessableQuestion(ApiError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_code = "unprocessable_question"
    default_detail = "The question could not be turned into a market specification."


class DependencyUnavailable(ApiError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = "dependency_unavailable"
    default_detail = "A required service is unavailable. Try again shortly."


class CsrfFailed(exceptions.PermissionDenied):
    default_code = "csrf_failed"
    default_detail = "CSRF check failed. Fetch /api/v1/auth/csrf and send X-CSRFToken."


# DRF default codes → envelope codes.
_CODE_MAP: dict[str, str] = {
    "invalid": "validation_error",
    "parse_error": "validation_error",
    "required": "validation_error",
    "authentication_failed": "not_authenticated",
    "not_authenticated": "not_authenticated",
    # An error-code mapping, not a password.
    "token_not_valid": "not_authenticated",  # nosec B105
    "user_not_found": "not_authenticated",
    "user_inactive": "not_authenticated",
    "permission_denied": "permission_denied",
    "csrf_failed": "csrf_failed",
    "not_found": "not_found",
    "throttled": "rate_limited",
    "method_not_allowed": "method_not_allowed",
    "unsupported_media_type": "unsupported_media_type",
    "not_acceptable": "not_acceptable",
}

_SAFE_MESSAGES: dict[str, str] = {
    "validation_error": "Some fields are invalid.",
    "not_authenticated": "Sign in to continue.",
    "permission_denied": "You do not have permission to do this.",
    "not_found": "Not found.",
    "rate_limited": "Too many requests. Try again later.",
    "method_not_allowed": "Method not allowed.",
    "unsupported_media_type": "Send JSON with Content-Type: application/json.",
    "not_acceptable": "Not acceptable.",
    "internal_error": "Something went wrong. Quote the request ID if you report this.",
}


def error_body(
    code: str, message: str, details: dict[str, Any] | None = None
) -> dict[str, dict[str, Any]]:
    body: dict[str, Any] = {"code": code, "message": message, "request_id": get_request_id()}
    if details:
        body["details"] = details
    return {"error": body}


def _details_from(exc: exceptions.APIException) -> dict[str, Any] | None:
    detail = exc.detail
    if isinstance(detail, dict):
        return {str(k): v for k, v in detail.items()}
    if isinstance(detail, list):
        return {"non_field_errors": detail}
    return None


def _code_for(exc: exceptions.APIException) -> str:
    if isinstance(exc, ApiError | CsrfFailed):
        return str(exc.default_code)
    if isinstance(exc, exceptions.ValidationError | exceptions.ParseError):
        return "validation_error"
    codes = exc.get_codes()
    raw = codes if isinstance(codes, str) else str(exc.default_code)
    return _CODE_MAP.get(raw, _CODE_MAP.get(str(exc.default_code), "validation_error"))


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    if isinstance(exc, RequestDataTooBig):
        exc = PayloadTooLarge()
    elif isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()
    elif isinstance(exc, IntegrityError):
        log.warning("integrity_error", error=str(exc).splitlines()[0][:200])
        exc = Duplicate()

    # Imported here: rest_framework.views loads the authentication classes, which import
    # this module (CsrfFailed), so a top-level import would be circular.
    from rest_framework.views import exception_handler as drf_exception_handler

    response = drf_exception_handler(exc, context)
    if response is None:
        log.exception("unhandled_api_error", exc_info=exc)
        return Response(
            error_body("internal_error", _SAFE_MESSAGES["internal_error"]),
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    if not isinstance(exc, exceptions.APIException):  # not reached: converted above
        return Response(
            error_body("internal_error", _SAFE_MESSAGES["internal_error"]),
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    code = _code_for(exc)
    details = _details_from(exc) if code == "validation_error" else None
    if isinstance(exc, ApiError | CsrfFailed):
        message = str(exc.detail) if isinstance(exc.detail, str) else str(exc.default_detail)
    elif code == "rate_limited" and (wait := getattr(exc, "wait", None)):
        message = f"Too many requests. Try again in {int(wait)} seconds."
    else:
        message = _SAFE_MESSAGES.get(code, str(exc.default_detail))
    response.data = error_body(code, message, details)
    return response


# --- Non-DRF views (Django handler404 / handler500) ------------------------------


def json_not_found(request: HttpRequest, exception: Exception | None = None) -> JsonResponse:
    return JsonResponse(error_body("not_found", _SAFE_MESSAGES["not_found"]), status=404)


def json_server_error(request: HttpRequest) -> JsonResponse:
    return JsonResponse(error_body("internal_error", _SAFE_MESSAGES["internal_error"]), status=500)


def json_permission_denied(
    request: HttpRequest, exception: Exception | None = None
) -> JsonResponse:
    return JsonResponse(
        error_body("permission_denied", _SAFE_MESSAGES["permission_denied"]), status=403
    )


def json_bad_request(request: HttpRequest, exception: Exception | None = None) -> JsonResponse:
    return JsonResponse(error_body("validation_error", "Bad request."), status=400)


def csrf_failure(request: HttpRequest, reason: str = "") -> JsonResponse:
    return JsonResponse(error_body("csrf_failed", str(CsrfFailed.default_detail)), status=403)
