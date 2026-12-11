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
            manifest_path.write_text(
                json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
        missing = [f.name for f in RAW_FILES if not (raw_dir / f.name).exists()]
        if missing:
            raise CommandError(f"missing raw files: {missing}; run without --offline")
        self._build(root, raw_dir)

    def _build(self, root: Path, raw: Path) -> None:
        naics = builders.naics_codes(
            raw / "naics_2022_codes.xlsx", raw / "naics_2022_descriptions.xlsx"
        )
        isic = builders.isic_codes(raw / "isic_rev4_structure.txt")
        isic_classes = {r.code for r in isic if r.level == 4}
        nic_sub = builders.nic_subclasses(builders.pdf_text(raw / "nic_2008.pdf"), isic_classes)
        nic = builders.nic_from_isic(isic, nic_sub)
        if dropped := len(nic_sub) - (len(nic) - len(isic)):
            self.stdout.write(self.style.WARNING(f"nic_2008: {dropped} sub-classes without class"))
        nace = builders.nace_codes(raw / "nace_r2_1.tsv")
        nace2 = builders.nace2_codes(raw / "nace_r2_1_to_nace_r2.tsv")
        uk = builders.uk_sic_codes(raw / "uk_sic_2007_structure.xlsx")
        hs = builders.hs_codes(raw / "hs_2022.json")
        for slug, rows in (
            ("naics_2022", naics),
            ("isic_r4", isic),
            ("nic_2008", nic),
            ("nace_r2_1", nace),
            ("nace_r2", nace2),
            ("uk_sic_2007", uk),
            ("hs_2022", hs),
        ):
            builders.write_codes(root / slug / "codes.csv", rows)
            self.stdout.write(f"{slug}: {len(rows)} codes")

        naics_isic = builders.naics_to_isic(raw / "naics_2022_to_isic_4.xlsx")
        # NACE Rev. 2 is the hub for the European systems: NACE Rev. 2.1 → NACE Rev. 2 (Eurostat)
        # → ISIC Rev. 4 (UNSD); UK SIC 2007 is NACE Rev. 2 down to the 4-digit class.
        nace21_nace2 = builders.nace21_to_nace2(raw / "nace_r2_1_to_nace_r2.tsv")
        nace2_isic = builders.unsd_correspondence(raw / "nace_r2_to_isic_4.txt")
        uk_nace2 = builders.uk_sic_to_nace2(uk)
        unknown = {b for _, b, _ in uk_nace2} - {a for a, _, _ in nace2_isic}
        if unknown:
            raise CommandError(f"UK SIC headings missing from NACE Rev. 2: {sorted(unknown)[:10]}")
        nace_isic = builders.compose(nace21_nace2, nace2_isic)
        uk_isic = builders.compose(uk_nace2, nace2_isic)
        uk_nace = builders.compose(uk_nace2, builders.reverse_links(nace21_nace2))
        # HS 2022 → HS 2017 → CPC 2.1 → ISIC Rev. 4, all UNSD tables.
        hs_isic = builders.compose(
            builders.hs2022_to_hs2017(raw / "hs_2022_to_hs_2017.xlsx"),
            builders.unsd_correspondence(raw / "cpc_2_1_to_hs_2017.csv", builders.hs_code),
            builders.unsd_correspondence(raw / "cpc_2_1_to_isic_4.txt"),
        )
        nic_isic = builders.nic_to_isic(nic)
        concordances = {
            "naics_2022__isic_r4": naics_isic,
            "isic_r4__naics_2022": [
                builders.ConcordanceRow(r.to_code, r.from_code, "partial", "") for r in naics_isic
            ],
            "nic_2008__isic_r4": builders.concordance_rows(nic_isic),
            "isic_r4__nic_2008": builders.concordance_rows(builders.reverse_links(nic_isic)),
            # The official correspondence itself, kept so that Rev. 2 sources (Eurostat SBS) can
            # be queried with the Rev. 2 codes a Rev. 2.1 code corresponds to.
            "nace_r2_1__nace_r2": builders.concordance_rows(nace21_nace2),
            "nace_r2__nace_r2_1": builders.concordance_rows(builders.reverse_links(nace21_nace2)),
            "nace_r2_1__isic_r4": builders.concordance_rows(nace_isic),
            "isic_r4__nace_r2_1": builders.concordance_rows(builders.reverse_links(nace_isic)),
            "uk_sic_2007__isic_r4": builders.concordance_rows(uk_isic),
            "isic_r4__uk_sic_2007": builders.concordance_rows(builders.reverse_links(uk_isic)),
            "uk_sic_2007__nace_r2_1": builders.concordance_rows(uk_nace),
            "nace_r2_1__uk_sic_2007": builders.concordance_rows(builders.reverse_links(uk_nace)),
            "hs_2022__isic_r4": builders.concordance_rows(hs_isic),
            "isic_r4__hs_2022": builders.concordance_rows(builders.reverse_links(hs_isic)),
        }
        for name, links in concordances.items():
            # Several NAICS codes map to one ISIC code: dedupe the reverse direction.
            unique = list({(r.from_code, r.to_code): r for r in links}.values())
            builders.write_concordance(root / "concordances" / f"{name}.csv", unique)
            exact = sum(1 for r in unique if r.relation == "exact")
            self.stdout.write(f"concordance {name}: {len(unique)} links ({exact} exact)")
        self.stdout.write(self.style.SUCCESS("Taxonomy CSVs rebuilt. Next: load_taxonomy."))
