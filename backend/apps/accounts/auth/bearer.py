"""Excel add-in bearer tokens, interim local mode (security.md §4.3, ADR AD-14).

Until Entra Office SSO is available, the add-in signs in with email + password
(`POST /auth/addin/token`) and sends `Authorization: Bearer <access>` on every call.

Add-in tokens are kept apart from the web app's cookie tokens in two ways:
- their own token types (`addin_access`, `addin_refresh`), so the cookie authentication and
  `POST /auth/refresh` (which expect `access` / `refresh`) reject them;
- the audience claim `aud: tamsquare-addin`, which this module requires, so a cookie token
  (no `aud`) is never accepted as a bearer token.

Bearer requests carry no ambient credentials, so they skip CSRF. A request that sends both a
bearer token and the `tam_access` cookie is rejected (mixed-mode confusion).
"""

from __future__ import annotations

from functools import cache
from typing import Any

from rest_framework import status
from rest_framework.request import Request
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.backends import TokenBackend
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken, Token

from apps.accounts.auth.cookies import ACCESS_COOKIE
from core.exceptions import ApiError

ADDIN_AUDIENCE = "tamsquare-addin"


@cache
def addin_token_backend() -> TokenBackend:
    """Same key and algorithm as the cookie tokens, plus the add-in audience (set and checked)."""
    return TokenBackend(
        api_settings.ALGORITHM,
        api_settings.SIGNING_KEY,
        api_settings.VERIFYING_KEY,
        ADDIN_AUDIENCE,
        api_settings.ISSUER,
        api_settings.JWK_URL,
        api_settings.LEEWAY,
        api_settings.JSON_ENCODER,
    )


class AddinAccessToken(AccessToken):
    token_type = "addin_access"  # noqa: S105  # nosec B105 (a token type, not a secret)

    def get_token_backend(self) -> TokenBackend:
        return addin_token_backend()


class AddinRefreshToken(RefreshToken):
    token_type = "addin_refresh"  # noqa: S105  # nosec B105
    access_token_class = AddinAccessToken

    def get_token_backend(self) -> TokenBackend:
        return addin_token_backend()


def access_lifetime_seconds() -> int:
    return int(api_settings.ACCESS_TOKEN_LIFETIME.total_seconds())


class BearerTokenInvalid(ApiError):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_code = "not_authenticated"
    default_detail = "The access token is invalid or has expired. Refresh it or sign in again."


class MixedCredentials(ApiError):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_code = "not_authenticated"
    default_detail = "Send either a bearer token or the session cookie, not both."


class AddinBearerAuthentication(JWTAuthentication):
    """`Authorization: Bearer <add-in access token>`; no CSRF (no ambient credentials)."""

    def authenticate(self, request: Request) -> tuple[Any, Token] | None:  # type: ignore[override]
        header = self.get_header(request)
        if header is None:
            return None
        raw = self.get_raw_token(header)
        if raw is None:  # some other Authorization scheme: not ours
            return None
        if request.COOKIES.get(ACCESS_COOKIE):
            raise MixedCredentials()
        validated = self.get_validated_token(raw)
        return self.get_user(validated), validated

    def get_validated_token(self, raw_token: bytes) -> Token:
        try:
            token = AddinAccessToken(raw_token)  # type: ignore[arg-type]
        except TokenError:
            raise BearerTokenInvalid() from None
        if token.payload.get("aud") != ADDIN_AUDIENCE:  # also enforced by the backend
            raise BearerTokenInvalid()
        return token

    def authenticate_header(self, request: Request) -> str:
        return 'Bearer realm="api"'
