"""Fetch one series from a source and record its facts (for manual checks).

python manage.py fetch_series census_cbp --geo US --system naics_2022 --code 541940
python manage.py fetch_series world_bank --geo IN --measure gdp --measure population
python manage.py fetch_series sec_edgar --geo US --entity 320193
"""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.sources.connectors.base import ConnectorError, SeriesQuery
from apps.sources.ingest import ingest
from apps.sources.registry import CONNECTORS


class Command(BaseCommand):
    help = "Fetch a series from a data source and record facts."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("source", choices=sorted(CONNECTORS))
        parser.add_argument("--geo", required=True)
        parser.add_argument("--system")
        parser.add_argument("--code")
        parser.add_argument("--year", type=int)
        parser.add_argument("--measure", action="append", default=[])
        parser.add_argument("--entity")

    def handle(self, *args: Any, **options: Any) -> None:
        query = SeriesQuery(
            geography=options["geo"],
            industry_system=options["system"],
            industry_code=options["code"],
            year=options["year"],
            measures=tuple(options["measure"]),
            entity_id=options["entity"],
        )
        try:
            result = ingest(options["source"], query)
        except ConnectorError as exc:
            raise CommandError(str(exc)) from exc
        for fact in result.facts:
            self.stdout.write(f"{fact.id}  {fact.value:>24f}  {fact.unit:<8} {fact.label}")
        self.stdout.write(
            self.style.SUCCESS(
                f"{len(result.facts)} facts ({result.created} new) "
                f"from {result.snapshots} responses."
            )
        )
