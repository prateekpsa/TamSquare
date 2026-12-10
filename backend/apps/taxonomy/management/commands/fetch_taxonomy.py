"""Download official code lists and concordances and rebuild data/taxonomy/*.csv.

    python manage.py fetch_taxonomy          # download, then build CSVs
    python manage.py fetch_taxonomy --offline  # rebuild CSVs from data/taxonomy/raw/

Raw downloads go to data/taxonomy/raw/ (git-ignored); the CSVs and manifest.json (source URL,
retrieval time, SHA-256 of each raw file) are versioned. Run load_taxonomy afterwards.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from apps.taxonomy import builders
from apps.taxonomy.sources import ALLOWED_HOSTS, RAW_FILES
from core.http import SourceHttpClient


class Command(BaseCommand):
    help = "Download official classification files and rebuild the taxonomy CSVs."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--offline", action="store_true", help="Use existing raw files.")

    def handle(self, *args: Any, **options: Any) -> None:
        root: Path = settings.TAXONOMY_DATA_DIR
        raw_dir = root / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = root / "manifest.json"
        manifest: dict[str, Any] = (
            json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
        )
        if not options["offline"]:
            client = SourceHttpClient(
                slug="taxonomy", allowed_hosts=ALLOWED_HOSTS, timeout_seconds=120
            )
            for f in RAW_FILES:
                response = client.get(f.url)
                if response.status_code != 200:
                    raise CommandError(f"{f.name}: HTTP {response.status_code}")
                (raw_dir / f.name).write_bytes(response.content)
                manifest[f.name] = {
                    "url": f.url,
                    "licence": f.licence,
                    "retrieved_at": timezone.now().isoformat(),
                    "sha256": hashlib.sha256(response.content).hexdigest(),
                    "bytes": len(response.content),
                }
                self.stdout.write(f"downloaded {f.name} ({len(response.content):,} bytes)")
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        missing = [f.name for f in RAW_FILES if not (raw_dir / f.name).exists()]
        if missing:
            raise CommandError(f"missing raw files: {missing}; run without --offline")
        self._build(root, raw_dir)

    def _build(self, root: Path, raw: Path) -> None:
        naics = builders.naics_codes(
            raw / "naics_2022_codes.xlsx", raw / "naics_2022_descriptions.xlsx"
        )
        isic = builders.isic_codes(raw / "isic_rev4_structure.txt")
        nic = builders.nic_from_isic(isic)
        nace = builders.nace_codes(raw / "nace_r2_1.tsv")
        uk = builders.uk_sic_codes(raw / "uk_sic_2007_structure.xlsx")
        hs = builders.hs_codes(raw / "hs_2022.json")
        for slug, rows in (
            ("naics_2022", naics),
            ("isic_r4", isic),
            ("nic_2008", nic),
            ("nace_r2_1", nace),
            ("uk_sic_2007", uk),
            ("hs_2022", hs),
        ):
            builders.write_codes(root / slug / "codes.csv", rows)
            self.stdout.write(f"{slug}: {len(rows)} codes")

        naics_isic = builders.naics_to_isic(raw / "naics_2022_to_isic_4.xlsx")
        concordances = {
            "naics_2022__isic_r4": naics_isic,
            "isic_r4__naics_2022": [
                builders.ConcordanceRow(r.to_code, r.from_code, "partial", "") for r in naics_isic
            ],
            "nic_2008__isic_r4": builders.identity_concordance(nic),
            "isic_r4__nic_2008": builders.identity_concordance(isic),
            "uk_sic_2007__isic_r4": builders.uk_sic_to_isic_divisions(uk),
        }
        for name, links in concordances.items():
            # Several NAICS codes map to one ISIC code: dedupe the reverse direction.
            unique = list({(r.from_code, r.to_code): r for r in links}.values())
            builders.write_concordance(root / "concordances" / f"{name}.csv", unique)
            self.stdout.write(f"concordance {name}: {len(unique)} links")
        self.stdout.write(self.style.SUCCESS("Taxonomy CSVs rebuilt. Next: load_taxonomy."))
