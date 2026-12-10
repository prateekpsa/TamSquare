"""search_codes() and crosswalk() (file_structure.md §2)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Q, QuerySet
from pgvector.django import CosineDistance

from apps.taxonomy.embeddings import EmbeddingError, embed_query
from apps.taxonomy.models import CodeConcordance, IndustryCode
from core.logging import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class CodeMatch:
    code: IndustryCode
    score: Decimal  # 0–1, higher is better
    method: str  # "vector" or "text"


def _codes(system: str | None) -> QuerySet[IndustryCode]:
    qs = IndustryCode.objects.select_related("system")
    return qs.filter(system__slug=system) if system else qs


def _text_search(query: str, system: str | None, limit: int) -> list[CodeMatch]:
    words = [w for w in query.lower().split() if len(w) > 2][:8]
    if not words:
        return []
    condition = Q()
    for word in words:
        condition |= Q(title__icontains=word) | Q(description__icontains=word)
    candidates = list(_codes(system).filter(condition)[:500])

    def score(code: IndustryCode) -> Decimal:
        title = code.title.lower()
        hits = sum(1 for w in words if w in title) * 2 + sum(
            1 for w in words if w in code.description.lower()
        )
        return Decimal(hits) / Decimal(3 * len(words))

    ranked = sorted(candidates, key=lambda c: (-score(c), -c.level, c.code))[:limit]
    return [
        CodeMatch(c, min(score(c), Decimal(1)).quantize(Decimal("0.001")), "text") for c in ranked
    ]


def search_codes(query: str, system: str | None = None, limit: int = 10) -> list[CodeMatch]:
    """Rank codes by semantic similarity; fall back to keyword match if embeddings are missing."""
    query = query.strip()[:500]
    if not query:
        return []
    embedded = _codes(system).filter(embedding__isnull=False)
    if embedded.exists():
        try:
            vector = embed_query(query)
        except EmbeddingError as exc:
            log.warning("embedding_unavailable_falling_back", error=str(exc))
        else:
            rows = embedded.annotate(distance=CosineDistance("embedding", vector)).order_by(
                "distance"
            )[:limit]
            return [
                CodeMatch(
                    row,
                    max(Decimal(0), Decimal(1) - Decimal(str(row.distance))).quantize(
                        Decimal("0.001")
                    ),
                    "vector",
                )
                for row in rows
            ]
    return _text_search(query, system, limit)


def crosswalk(code: IndustryCode, to_system: str | None = None) -> list[CodeConcordance]:
    """Concordance rows from `code` (optionally only into one target system)."""
    qs = CodeConcordance.objects.filter(from_code=code).select_related("to_code__system")
    if to_system:
        qs = qs.filter(to_code__system__slug=to_system)
    return list(qs.order_by("-weight", "to_code__code"))
