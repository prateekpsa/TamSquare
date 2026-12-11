"""Load data/sources/data_sources.json into sources_datasource (idempotent upsert by slug).

`enabled` and health fields are left alone on existing rows: admins control those.
The one exception is a seed entry with `"enabled": false` (a licence block, see its
`disabled_reason`): the source is switched off on every sync.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.sources.models import DataSource

FIELDS = (
    "name",
    "publisher",
    "default_tier",
    "licence_name",
    "licence_url",
    "attribution_text",
    "base_url",
    "api_key_env_var",
    "rate_limit_per_second",
    "rate_limit_per_day",
)


class Command(BaseCommand):
    help = "Create or update data sources from data/sources/data_sources.json."

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        seed = json.loads(settings.DATA_SOURCES_SEED.read_text(encoding="utf-8"))
        created = updated = 0
        for item in seed["sources"]:
            values = {f: item.get(f) for f in FIELDS}
            values["attribution_text"] = values["attribution_text"] or ""
            if values["rate_limit_per_second"] is not None:
                values["rate_limit_per_second"] = Decimal(str(values["rate_limit_per_second"]))
            if item.get("enabled") is False:
                values["enabled"] = False
            _, was_created = DataSource.objects.update_or_create(slug=item["slug"], defaults=values)
            created += int(was_created)
            updated += int(not was_created)
        self.stdout.write(self.style.SUCCESS(f"Sources: {created} created, {updated} updated."))
