"""Database roles: the owner connection and the least-privilege application role.

See infra/postgres/app_role.sql and the DATABASES comment in config/settings/base.py.
"""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.db import connections, transaction

APP_ROLE_SQL = Path(settings.BASE_DIR).parent / "infra" / "postgres" / "app_role.sql"


def owner_alias() -> str:
    """The connection that owns the tables: "owner" when DATABASE_OWNER_URL is set."""
    return "owner" if "owner" in settings.DATABASES else "default"


def apply_app_role(role: str, password: str = "", *, using: str | None = None) -> None:  # nosec B107 - empty means "leave the password unchanged"
    """Create or update `role` and its grants by running app_role.sql as the owner.

    An empty password leaves the role's login and password unchanged (a new role is NOLOGIN).
    The settings are transaction-local, so the password does not outlive the transaction.
    """
    sql = APP_ROLE_SQL.read_text(encoding="utf-8")
    alias = using or owner_alias()
    with transaction.atomic(using=alias), connections[alias].cursor() as cursor:
        cursor.execute(
            "SELECT set_config('tamsquare.app_role', %s, true),"
            " set_config('tamsquare.app_password', %s, true)",
            [role, password],
        )
        cursor.execute(sql)
        cursor.execute("SELECT set_config('tamsquare.app_password', '', true)")
