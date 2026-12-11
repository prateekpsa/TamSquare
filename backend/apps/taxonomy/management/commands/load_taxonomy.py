"""Load data/taxonomy/<system>/codes.csv and concordances/*.csv (idempotent upsert).

    python manage.py load_taxonomy                 # every system whose CSV exists
    python manage.py load_taxonomy --system naics_2022

Embeddings are filled separately by embed_codes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction

from apps.taxonomy.builders import read_csv
from apps.taxonomy.models import ClassificationSystem, CodeConcordance, IndustryCode
from apps.taxonomy.sources import CONCORDANCE_SOURCES, SYSTEMS


class Command(BaseCommand):
    help = "Load classification systems, codes and concordances from data/taxonomy/."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--system", action="append", choices=sorted(SYSTEMS))

    def handle(self, *args: Any, **options: Any) -> None:
        root: Path = settings.TAXONOMY_DATA_DIR
        wanted = options["system"] or list(SYSTEMS)
        for slug in wanted:
            path = root / slug / "codes.csv"
            if not path.exists():
                self.stdout.write(self.style.WARNING(f"{slug}: {path} not found, skipped"))
                continue
            count = self._load_system(slug, read_csv(path))
            self.stdout.write(f"{slug}: {count} codes")
        for path in sorted((root / "concordances").glob("*__*.csv")):
            from_slug, to_slug = path.stem.split("__")
            if from_slug in wanted or to_slug in wanted:
                count = self._load_concordance(from_slug, to_slug, read_csv(path))
                self.stdout.write(f"concordance {path.stem}: {count} links")
        self.stdout.write(self.style.SUCCESS("Taxonomy loaded. Next: embed_codes."))

    @transaction.atomic
    def _load_system(self, slug: str, rows: list[dict[str, str]]) -> int:
        meta = SYSTEMS[slug]
        system, _ = ClassificationSystem.objects.update_or_create(slug=slug, defaults=meta)
        IndustryCode.objects.bulk_create(
            [
                IndustryCode(
                    system=system,
                    code=r["code"],
                    title=r["title"][:500],
                    description=r.get("description", ""),
                    level=int(r["level"]),
                )
                for r in rows
            ],
            update_conflicts=True,
            unique_fields=["system", "code"],
            update_fields=["title", "description", "level", "updated_at"],
            batch_size=1000,
        )
        ids = dict(IndustryCode.objects.filter(system=system).values_list("code", "id"))
        to_update = []
        for r in rows:
            parent_id = ids.get(r["parent"]) if r["parent"] else None
            to_update.append(IndustryCode(id=ids[r["code"]], parent_id=parent_id))
        IndustryCode.objects.bulk_update(to_update, ["parent"], batch_size=1000)
        return len(rows)

    @transaction.atomic
    def _load_concordance(self, from_slug: str, to_slug: str, rows: list[dict[str, str]]) -> int:
        from_ids = dict(
            IndustryCode.objects.filter(system__slug=from_slug).values_list("code", "id")
        )
        to_ids = dict(IndustryCode.objects.filter(system__slug=to_slug).values_list("code", "id"))
        name = f"{from_slug}__{to_slug}"
        source_url = CONCORDANCE_SOURCES.get(name, SYSTEMS[from_slug]["source_url"])
        links = []
        for r in rows:
            a, b = from_ids.get(r["from_code"]), to_ids.get(r["to_code"])
            if a is None or b is None or a == b:
                continue
            links.append(
                CodeConcordance(
                    from_code_id=a,
                    to_code_id=b,
                    relation=r["relation"],
                    weight=r["weight"] or None,
                    source_url=source_url,
                )
            )
        CodeConcordance.objects.bulk_create(
            links,
            update_conflicts=True,
            unique_fields=["from_code", "to_code"],
            update_fields=["relation", "weight", "source_url", "updated_at"],
            batch_size=1000,
        )
        return len(links)
