"""Cookie JWT authentication with CSRF enforcement (security.md §4.1, §4.2).

The access token is read from the HttpOnly `tam_access` cookie only. Because a cookie is an
ambient credential, unsafe methods must also pass Django's CSRF check. Excel add-in bearer
tokens are handled by `apps.accounts.auth.bearer.AddinBearerAuthentication` (no ambient
credential, so no CSRF); Entra ID bearer tokens (add-in SSO, MCP) are planned.
"""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest
from django.middleware.csrf import CsrfViewMiddleware
from rest_framework.request import Request
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError

from apps.accounts.auth.cookies import ACCESS_COOKIE
from core.exceptions import CsrfFailed


class _CsrfCheck(CsrfViewMiddleware):
    def _reject(self, request: HttpRequest, reason: str) -> Any:
        return reason


def enforce_csrf(request: Request | HttpRequest) -> None:
    """Raise CsrfFailed unless the request carries a valid CSRF token (unsafe methods only)."""
    django_request = request._request if isinstance(request, Request) else request
    check = _CsrfCheck(lambda _req: None)  # type: ignore[arg-type,return-value]
    check.process_request(django_request)
    reason = check.process_view(django_request, None, (), {})  # type: ignore[arg-type]
    if reason:
        raise CsrfFailed()


class CookieJWTAuthentication(JWTAuthentication):
    def authenticate(self, request: Request) -> tuple[Any, Any] | None:  # type: ignore[override]
        raw = request.COOKIES.get(ACCESS_COOKIE)
        if not raw:
            return None
        try:
            validated = self.get_validated_token(raw.encode())
        except (InvalidToken, TokenError):
            # An expired cookie is "not signed in", so the client refreshes and retries.
            return None
        user = self.get_user(validated)
        if not user or not user.is_active:
            return None
        enforce_csrf(request)
        return user, validated

    def authenticate_header(self, request: Request) -> str:
        # Makes DRF answer 401 (not 403) for anonymous requests.
        return 'Cookie realm="api"'
