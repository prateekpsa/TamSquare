"""/api/v1/auth/addin/* : Excel add-in sign-in with bearer tokens (api_contracts.md §2.2, AD-14).

Interim until Entra Office SSO. Tokens go in the response body (the add-in keeps them in
memory only); no cookies are set, so CSRF does not apply.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth import authenticate
from django.contrib.auth.models import update_last_login
from django.db import transaction
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.auth.bearer import AddinRefreshToken, access_lifetime_seconds
from apps.accounts.auth.reuse import revoke_on_refresh_reuse
from apps.accounts.models import User
from apps.accounts.serializers import LoginSerializer, MeSerializer
from apps.accounts.views import InvalidCredentials, SessionExpired
from apps.audit.services import record_event
from core.throttles import AuthIPThrottle


class AddinRefreshSerializer(serializers.Serializer):
    refresh = serializers.CharField(max_length=4096)


def _token_response(refresh: RefreshToken, **extra: Any) -> Response:
    body = {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
        "expires_in": access_lifetime_seconds(),
        **extra,
    }
    response = Response(body)
    response["Cache-Control"] = "no-store"
    return response


class _AddinAuthView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthIPThrottle]


class AddinTokenView(_AddinAuthView):
    @extend_schema(
        request=LoginSerializer,
        responses={
            200: inline_serializer(
                "AddinTokenResponse",
                {
                    "access": serializers.CharField(),
                    "refresh": serializers.CharField(),
                    "expires_in": serializers.IntegerField(),
                    "user": MeSerializer(),
                },
            )
        },
    )
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request._request,
            username=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
        )
        if user is None or not user.is_active:
            record_event(
                "auth.login_failed",
                "user",
                "-",
                request=request,
                data={"reason": "credentials", "client": "addin"},
            )
            raise InvalidCredentials()
        refresh = AddinRefreshToken.for_user(user)
        update_last_login(None, user)  # type: ignore[arg-type]
        record_event(
            "auth.login",
            "user",
            str(user.pk),
            actor=user,
            request=request,
            data={"client": "addin"},
        )
        return _token_response(refresh, user=MeSerializer(user).data)


class AddinRefreshView(_AddinAuthView):
    @extend_schema(
        request=AddinRefreshSerializer,
        responses={
            200: inline_serializer(
                "AddinRefreshResponse",
                {
                    "access": serializers.CharField(),
                    "refresh": serializers.CharField(),
                    "expires_in": serializers.IntegerField(),
                },
            )
        },
    )
    def post(self, request: Request) -> Response:
        serializer = AddinRefreshSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        raw = serializer.validated_data["refresh"]
        refresh = self._rotate(raw)
        if refresh is None:
            # Outside the rotation transaction, so the revocation and its audit row persist.
            revoke_on_refresh_reuse(AddinRefreshToken, raw, request=request, client="addin")
            raise SessionExpired()
        return _token_response(refresh)

    @staticmethod
    @transaction.atomic
    def _rotate(raw: str) -> RefreshToken | None:
        """Blacklist the used refresh token and issue a new one; None if it is not usable."""
        try:  # signature, expiry, token type, audience, blacklist
            old = AddinRefreshToken(raw)  # type: ignore[arg-type]
        except TokenError:
            return None
        # Lock the row so two concurrent refreshes with the same token cannot both succeed.
        outstanding = (
            OutstandingToken.objects.select_for_update(of=("self",))
            .filter(jti=old[api_settings.JTI_CLAIM])
            .first()
        )
        if outstanding is None or BlacklistedToken.objects.filter(token=outstanding).exists():
            return None
        user_id = str(old.payload.get(api_settings.USER_ID_CLAIM, ""))
        user = User.objects.filter(pk=user_id, is_active=True).first() if user_id else None
        if user is None:
            return None
        BlacklistedToken.objects.create(token=outstanding)
        return AddinRefreshToken.for_user(user)
