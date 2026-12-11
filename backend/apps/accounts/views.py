"""/api/v1/auth/* (api_contracts.md §2.1, local sign-in variant; ADR AD-13)."""

from __future__ import annotations

from typing import Any

from django.contrib.auth import authenticate
from django.contrib.auth.models import update_last_login
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.auth.authentication import enforce_csrf
from apps.accounts.auth.cookies import REFRESH_COOKIE, clear_auth_cookies, set_auth_cookies
from apps.accounts.auth.reuse import revoke_on_refresh_reuse
from apps.accounts.models import User
from apps.accounts.serializers import LoginSerializer, MeSerializer
from apps.audit.services import record_event
from core.exceptions import ApiError
from core.throttles import AuthIPThrottle


class InvalidCredentials(ApiError):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_code = "not_authenticated"
    default_detail = "Email or password is incorrect."


class SessionExpired(ApiError):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_code = "not_authenticated"
    default_detail = "Your session has ended. Sign in again."


class _AuthView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthIPThrottle]


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(_AuthView):
    @extend_schema(responses={204: None})
    def get(self, request: Request) -> Response:
        return Response(status=status.HTTP_204_NO_CONTENT)


class LoginView(_AuthView):
    @extend_schema(request=LoginSerializer, responses={200: MeSerializer})
    def post(self, request: Request) -> Response:
        enforce_csrf(request)  # login CSRF: a third-party page must not sign the user in
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request._request,
            username=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
        )
        if user is None or not user.is_active:
            record_event(
                "auth.login_failed", "user", "-", request=request, data={"reason": "credentials"}
            )
            raise InvalidCredentials()
        refresh = RefreshToken.for_user(user)
        update_last_login(None, user)  # type: ignore[arg-type]
        response = Response(MeSerializer(user).data)
        set_auth_cookies(response, access=str(refresh.access_token), refresh=str(refresh))
        record_event("auth.login", "user", str(user.pk), actor=user, request=request)
        return response


class RefreshView(_AuthView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request: Request) -> Response:
        enforce_csrf(request)
        raw = request.COOKIES.get(REFRESH_COOKIE)
        if not raw:
            raise SessionExpired()
        serializer = TokenRefreshSerializer(data={"refresh": raw})
        try:
            serializer.is_valid(raise_exception=True)
        except Exception:  # invalid, expired or blacklisted (reuse of a rotated token)
            if revoke_on_refresh_reuse(RefreshToken, raw, request=request, client="web"):
                # Replay of a rotated token: every refresh token of the user is now revoked.
                response = self.handle_exception(SessionExpired())
                clear_auth_cookies(response)
                return response
            raise SessionExpired() from None
        data = serializer.validated_data
        response = Response(status=status.HTTP_204_NO_CONTENT)
        set_auth_cookies(response, access=data["access"], refresh=data.get("refresh", raw))
        return response


class LogoutView(_AuthView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request: Request) -> Response:
        enforce_csrf(request)
        raw = request.COOKIES.get(REFRESH_COOKIE)
        actor_id = "-"
        actor = None
        if raw:
            try:
                token = RefreshToken(raw)  # type: ignore[arg-type]
                actor_id = str(token.payload.get("user_id", "-"))
                token.blacklist()
                # The endpoint authenticates nobody (an expired access cookie must still log
                # out), so name the actor from the verified refresh token for the audit log.
                actor = User.objects.filter(pk=actor_id).first()
            except TokenError:
                pass  # already expired or blacklisted: logging out is still fine
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_auth_cookies(response)
        record_event("auth.logout", "user", actor_id, actor=actor, request=request)
        return response


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: MeSerializer})
    def get(self, request: Request) -> Response:
        return Response(MeSerializer(request.user).data)
