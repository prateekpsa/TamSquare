"""Refresh-token reuse detection (security.md §4.1, §4.3).

Refresh tokens rotate on every use and the used one is blacklisted, so a refresh token that is
still correctly signed and unexpired but already blacklisted has been presented a second time:
the legitimate client and someone else both hold it (or it is replayed after logout). The
server cannot tell which caller is which, so it revokes every outstanding refresh token of that
user, web and add-in alike, and the user signs in again. The attempt is audited as
`auth.refresh_reuse_detected` with the token's `jti` (never the token).

An expired, malformed, wrongly signed or wrongly typed token proves nothing about reuse and
revokes nothing.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction
from django.http import HttpRequest
from django.utils import timezone
from rest_framework.request import Request
from rest_framework_simplejwt.exceptions import TokenBackendError, TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken, Token

from apps.accounts.models import User
from apps.audit.services import record_event


def _replayed_token(token_class: type[RefreshToken], raw: str) -> RefreshToken | None:
    """The token if it passes every check except the blacklist and is blacklisted, else None."""
    try:
        token = token_class(raw, verify=False)  # type: ignore[arg-type]  # parse; verified next
        # Signature, expiry and (add-in) audience, exactly as a normal decode checks them.
        token.get_token_backend().decode(raw, verify=True)  # type: ignore[arg-type]
        # Expiry, jti and token type; Token.verify skips BlacklistMixin's blacklist check.
        Token.verify(token)
    except (TokenError, TokenBackendError):
        return None
    jti = token.payload[api_settings.JTI_CLAIM]
    if not BlacklistedToken.objects.filter(token__jti=jti).exists():
        return None
    return token


@transaction.atomic
def _revoke_all_refresh_tokens(user_id: str) -> int:
    live = OutstandingToken.objects.filter(
        user_id=user_id, expires_at__gt=timezone.now(), blacklistedtoken__isnull=True
    )
    rows = [BlacklistedToken(token=outstanding) for outstanding in live]
    # ignore_conflicts: a concurrent rotation or logout may blacklist one of them first.
    BlacklistedToken.objects.bulk_create(rows, ignore_conflicts=True)
    return len(rows)


def revoke_user_sessions(user_id: str) -> int:
    """Blacklist every live refresh token of a user (web and add-in), e.g. on deactivation."""
    return _revoke_all_refresh_tokens(user_id)


def revoke_on_refresh_reuse(
    token_class: type[RefreshToken],
    raw: str,
    *,
    request: Request | HttpRequest,
    client: str,
) -> bool:
    """Call after a refresh token was rejected. True if it was a replay (and all were revoked)."""
    token = _replayed_token(token_class, raw)
    if token is None:
        return False
    user_id = str(token.payload.get(api_settings.USER_ID_CLAIM, ""))
    user: Any = User.objects.filter(pk=user_id).first() if user_id else None
    revoked = _revoke_all_refresh_tokens(user_id) if user is not None else 0
    record_event(
        "auth.refresh_reuse_detected",
        "user",
        user_id or "-",
        actor=user,
        request=request,
        data={
            "jti": str(token.payload[api_settings.JTI_CLAIM]),
            "client": client,
            "revoked": revoked,
        },
    )
    return True
