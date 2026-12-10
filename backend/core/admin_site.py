"""Django admin site hardened for security.md §4.1 and §13.

- Only users with the `admin` role (and `is_staff`) may sign in or use the site; a staff flag
  alone is not enough.
- Admin sign-in POSTs are throttled per client IP (`admin_login` rate), like the API's auth
  endpoints, so the admin form is not an unthrottled password-guessing route.
- Every admin sign-in attempt is audited (`auth.login` / `auth.login_failed`, `via: admin`).
"""

from __future__ import annotations

from typing import Any

from django.contrib.admin import AdminSite
from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from rest_framework.throttling import SimpleRateThrottle

from core.roles import is_admin


class AdminLoginThrottle(SimpleRateThrottle):
    scope = "admin_login"

    def get_cache_key(self, request: Any, view: Any) -> str:
        return str(self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)})


class AdminRoleAuthenticationForm(AdminAuthenticationForm):
    def confirm_login_allowed(self, user: Any) -> None:
        super().confirm_login_allowed(user)
        if not is_admin(user):
            # Same message as a wrong password: do not reveal which accounts exist.
            raise ValidationError(
                self.error_messages["invalid_login"],
                code="invalid_login",
                params={"username": self.username_field.verbose_name},
            )


class TamAdminSite(AdminSite):
    login_form = AdminRoleAuthenticationForm

    def has_permission(self, request: HttpRequest) -> bool:
        return bool(super().has_permission(request) and is_admin(request.user))

    def login(self, request: HttpRequest, extra_context: dict[str, Any] | None = None) -> Any:
        if request.method != "POST":
            return super().login(request, extra_context)
        throttle = AdminLoginThrottle()
        # DRF throttles only read request.META, so a plain Django request works here.
        if not throttle.allow_request(request, None):  # type: ignore[arg-type]
            response = HttpResponse(
                "Too many sign-in attempts. Try again later.",
                status=429,
                content_type="text/plain; charset=utf-8",
            )
            wait = throttle.wait()
            if wait:
                response["Retry-After"] = str(int(wait) + 1)
            return response
        response = super().login(request, extra_context)
        from apps.audit.services import record_event  # apps load after core

        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and response.status_code == 302:
            record_event(
                "auth.login",
                "user",
                str(user.pk),
                actor=user,
                request=request,
                data={"via": "admin"},
            )
        else:
            record_event(
                "auth.login_failed",
                "user",
                "-",
                request=request,
                data={"reason": "credentials", "via": "admin"},
            )
        return response
