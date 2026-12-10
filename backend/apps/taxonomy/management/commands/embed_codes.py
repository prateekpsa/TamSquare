"""Fill IndustryCode.embedding with the local Ollama embedding model (nomic-embed-text).

    python manage.py embed_codes                      # codes without an embedding
    python manage.py embed_codes --system naics_2022  # one system
    python manage.py embed_codes --force              # recompute all (after a title change)

Runs on CPU in local development; ~13,000 codes take a while. It can be stopped and re-run:
it only processes codes that still have no embedding.
"""

from __future__ import annotations

import time
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.taxonomy.embeddings import EmbeddingError, code_document_text, embed_documents
from apps.taxonomy.models import IndustryCode


def _ancestors(code: IndustryCode, cache: dict[int, IndustryCode]) -> list[str]:
    titles: list[str] = []
    current = cache.get(code.parent_id) if code.parent_id else None
    while current is not None and len(titles) < 6:
        titles.insert(0, current.title)
        current = cache.get(current.parent_id) if current.parent_id else None
    return titles


class Command(BaseCommand):
    help = "Compute embeddings for industry codes with the local Ollama model."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--system", action="append")
        parser.add_argument("--force", action="store_true")
        parser.add_argument("--batch-size", type=int, default=32)

    def handle(self, *args: Any, **options: Any) -> None:
        qs = IndustryCode.objects.all()
        if options["system"]:
            qs = qs.filter(system__slug__in=options["system"])
        everything = {c.id: c for c in qs.only("id", "title", "parent_id")}
        todo = qs if options["force"] else qs.filter(embedding__isnull=True)
        todo_list = list(
            todo.order_by("system_id", "code").only("id", "title", "description", "parent_id")
        )
        total = len(todo_list)
        if not total:
            self.stdout.write("Nothing to embed.")
            return
        size = max(1, options["batch_size"])
        started = time.monotonic()
        done = 0
        for start in range(0, total, size):
            batch = todo_list[start : start + size]
            texts = [
                code_document_text(c.title, c.description, _ancestors(c, everything)) for c in batch
            ]
            try:
                vectors = embed_documents(texts)
            except EmbeddingError as exc:
                raise CommandError(f"{exc}. Is Ollama running with nomic-embed-text?") from exc
            for code, vector in zip(batch, vectors, strict=True):
                code.embedding = vector
            IndustryCode.objects.bulk_update(batch, ["embedding"])
            done += len(batch)
            rate = done / max(time.monotonic() - started, 0.001)
            self.stdout.write(f"{done}/{total} embedded ({rate:.1f}/s)")
        self.stdout.write(self.style.SUCCESS(f"Embedded {done} codes."))
