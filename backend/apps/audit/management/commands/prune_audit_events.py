"""Delete audit events older than the retention period (security.md §10: 2 years).

The append-only trigger (audit migration 0002) allows DELETE only inside a transaction that
sets `tamsquare.audit_prune = 'on'`, and only for rows older than 730 days; the application
role has no DELETE at all, so this runs on the owner connection when DATABASE_OWNER_URL is set.
Run it daily, e.g. `python manage.py prune_audit_events` from a scheduled job.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import connections, transaction

from apps.audit.db_roles import owner_alias
from apps.audit.services import record_event
from core.logging import get_logger

log = get_logger(__name__)

# Must match the interval in the trigger (migration 0002): it refuses younger rows.
TRIGGER_MIN_RETENTION_DAYS = 730

_WHERE = "occurred_at < now() - make_interval(days => %s)"


class Command(BaseCommand):
    help = "Delete audit events older than AUDIT_RETENTION_DAYS (default 730)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--dry-run", action="store_true", help="Count the rows that would be deleted."
        )
        parser.add_argument(
            "--database",
            default=None,
            help="Connection alias (default: 'owner' if configured, else 'default').",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        days = int(getattr(settings, "AUDIT_RETENTION_DAYS", TRIGGER_MIN_RETENTION_DAYS))
        if days < TRIGGER_MIN_RETENTION_DAYS:
            raise CommandError(
                f"AUDIT_RETENTION_DAYS={days} is shorter than the {TRIGGER_MIN_RETENTION_DAYS} "
                "days the database trigger allows."
            )
        alias = options["database"] or owner_alias()
        dry_run = bool(options["dry_run"])

        # The cutoff uses the database clock (now() = transaction start), like the trigger.
        with transaction.atomic(using=alias), connections[alias].cursor() as cursor:
            if dry_run:
                cursor.execute(f"SELECT count(*) FROM audit_auditevent WHERE {_WHERE}", [days])  # noqa: S608  # nosec B608 - _WHERE is a module constant
                count = int(cursor.fetchone()[0])
            else:
                cursor.execute("SET LOCAL tamsquare.audit_prune = 'on'")
                cursor.execute(f"DELETE FROM audit_auditevent WHERE {_WHERE}", [days])  # noqa: S608  # nosec B608 - _WHERE is a module constant
                count = cursor.rowcount
                # Close the window at once, in case this runs inside a longer transaction.
                cursor.execute("SET LOCAL tamsquare.audit_prune = 'off'")

        log.info("audit_pruned", deleted=count, retention_days=days, dry_run=dry_run)
        if not dry_run and count:
            record_event(
                "audit.pruned",
                "audit_event",
                "-",
                data={"deleted": count, "retention_days": days},
            )
        verb = "Would delete" if dry_run else "Deleted"
        self.stdout.write(
            self.style.SUCCESS(f"{verb} {count} audit events older than {days} days.")
        )
