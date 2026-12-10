"""DRF permission classes. Roles are Django groups (`viewer`, `analyst`, `admin`).

The backend enforces every check; `permissions_for()` (core.roles) only shapes the UI.
"""

from __future__ import annotations

from typing import Any

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from core.roles import (  # noqa: F401 - re-exported for callers
    ADMIN,
    ANALYST,
    ROLE_PERMISSIONS,
    ROLES,
    VIEWER,
    has_role,
    is_admin,
    permissions_for,
    roles_of,
)


class HasAnyRole(BasePermission):
    """Signed in and holding at least one role (new users get `viewer`)."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return bool(roles_of(request.user))


class IsAnalystOrAdmin(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        return has_role(request.user, ANALYST, ADMIN)


class IsAdminRole(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        return is_admin(request.user)


def can_view_estimate(user: Any, estimate: Any) -> bool:
    """Own estimates; shared (`public`/`internal`) ones; admins see confidential ones too."""
    if not roles_of(user):
        return False
    if estimate.created_by_id == user.pk or is_admin(user):
        return True
    return bool(estimate.confidentiality != "confidential")


def can_edit_estimate(user: Any, estimate: Any) -> bool:
    if is_admin(user):
        return True
    return bool(has_role(user, ANALYST) and estimate.created_by_id == user.pk)


def _estimate_of(obj: Any) -> Any:
    return obj if hasattr(obj, "confidentiality") else obj.estimate


class CanViewEstimate(BasePermission):
    """Object check for estimates and objects with an `.estimate` (nested routes)."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return bool(roles_of(request.user))

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        return can_view_estimate(request.user, _estimate_of(obj))


class IsEstimateOwnerOrAdmin(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        return bool(roles_of(request.user))

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        return can_edit_estimate(request.user, _estimate_of(obj))
