"""Create or update the least-privilege application role (infra/postgres/app_role.sql).

Runs as the owner connection (DATABASE_OWNER_URL). The role name is settings.DATABASE_APP_ROLE
(POSTGRES_APP_USER); the password is the one in DATABASE_URL when that URL already connects as
the role, otherwise POSTGRES_APP_PASSWORD. Idempotent: run it after every `migrate`.
"""

from __future__ import annotations

import os
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import connections

from apps.audit.db_roles import apply_app_role, owner_alias


class Command(BaseCommand):
    help = "Create or update the application database role and its grants (run as the owner)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--database",
            default=None,
            help="Owner connection alias (default: 'owner' if configured, else 'default').",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        alias = options["database"] or owner_alias()
        role = settings.DATABASE_APP_ROLE
        runtime = settings.DATABASES["default"]
        owner_user = connections[alias].settings_dict.get("USER")
        if owner_user == role:
            raise CommandError(
                f"The '{alias}' connection logs in as {role}; run this as the table owner "
                "(set DATABASE_OWNER_URL)."
            )
        if runtime.get("USER") == role:
            password = str(runtime.get("PASSWORD") or "")
        else:
            password = os.environ.get("POSTGRES_APP_PASSWORD", "")
        if not password:
            raise CommandError(
                f"No password for {role}: put it in DATABASE_URL or POSTGRES_APP_PASSWORD."
            )
        apply_app_role(role, password, using=alias)
        self.stdout.write(
            self.style.SUCCESS(
                f"Role {role}: read/write on application tables, SELECT/INSERT only on "
                "audit_auditevent, no DDL."
            )
        )
        if runtime.get("USER") != role:
            self.stdout.write(
                f"DATABASE_URL still connects as {runtime.get('USER')}; point it at {role} "
                "to use the role at runtime."
            )
