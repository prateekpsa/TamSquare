"""JWT cookie set / clear (security.md §4.1).

Access: `tam_access`, 10 minutes, HttpOnly, SameSite=Lax, Path=/.
Refresh: `tam_refresh`, 8 hours, HttpOnly, SameSite=Strict, Path=/api/v1/auth/ (refresh and
logout both need it), rotated on every use.
"""

from __future__ import annotations

from django.conf import settings
from django.http import HttpResponse

ACCESS_COOKIE = "tam_access"
REFRESH_COOKIE = "tam_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth/"


def set_auth_cookies(response: HttpResponse, *, access: str, refresh: str) -> None:
    jwt = settings.SIMPLE_JWT
    secure = settings.AUTH_COOKIE_SECURE
    response.set_cookie(
        ACCESS_COOKIE,
        access,
        max_age=int(jwt["ACCESS_TOKEN_LIFETIME"].total_seconds()),
        secure=secure,
        httponly=True,
        samesite="Lax",
        path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        max_age=int(jwt["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        secure=secure,
        httponly=True,
        samesite="Strict",
        path=REFRESH_COOKIE_PATH,
    )


def clear_auth_cookies(response: HttpResponse) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/", samesite="Lax")
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH, samesite="Strict")
