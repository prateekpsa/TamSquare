"""Role names and the permission list per role (api_contracts.md §3).

Kept free of DRF imports so models can use it without import cycles.
"""

from __future__ import annotations

from typing import Any

VIEWER = "viewer"
ANALYST = "analyst"
ADMIN = "admin"
ROLES: tuple[str, ...] = (VIEWER, ANALYST, ADMIN)

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    VIEWER: frozenset({"estimate.view", "export.create"}),
    ANALYST: frozenset(
        {
            "estimate.view",
            "estimate.create",
            "estimate.edit_own",
            "export.create",
            "published_figure.create",
            "snapshot.download",
        }
    ),
    ADMIN: frozenset(
        {
            "estimate.view",
            "estimate.view_confidential",
            "estimate.create",
            "estimate.edit_own",
            "estimate.edit_any",
            "export.create",
            "published_figure.create",
            "snapshot.download",
            "source.manage",
            "template.manage",
            "audit.read",
            "user.manage",
        }
    ),
}


def roles_of(user: Any) -> list[str]:
    if user is None or not user.is_authenticated:
        return []
    cached = getattr(user, "_tam_roles", None)
    if cached is None:
        names = set(user.groups.values_list("name", flat=True))
        if user.is_superuser:
            names.add(ADMIN)
        cached = [role for role in ROLES if role in names]
        user._tam_roles = cached
    return list(cached)


def has_role(user: Any, *roles: str) -> bool:
    return bool(set(roles_of(user)) & set(roles))


def is_admin(user: Any) -> bool:
    return has_role(user, ADMIN)


def permissions_for(user: Any) -> list[str]:
    perms: set[str] = set()
    for role in roles_of(user):
        perms |= ROLE_PERMISSIONS[role]
    return sorted(perms)
