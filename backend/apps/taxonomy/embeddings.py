"""Embeddings from the local Ollama install (nomic-embed-text, 768 dimensions).

Ollama runs on the developer machine (or our own server later), so code text never leaves
our infrastructure (architecture.md §4.6). nomic-embed-text expects task prefixes:
"search_document: " for stored texts and "search_query: " for queries.
"""

from __future__ import annotations

from collections.abc import Sequence

import httpx
from django.conf import settings

from apps.taxonomy.models import EMBEDDING_DIMENSIONS

DOCUMENT_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "


class EmbeddingError(Exception):
    pass


def _embed(texts: Sequence[str], timeout: float) -> list[list[float]]:
    try:
        response = httpx.post(
            f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/embed",
            json={"model": settings.OLLAMA_EMBED_MODEL, "input": list(texts)},
            timeout=timeout,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise EmbeddingError(f"Ollama embedding failed: {type(exc).__name__}") from None
    vectors = response.json().get("embeddings") or []
    if len(vectors) != len(texts) or any(len(v) != EMBEDDING_DIMENSIONS for v in vectors):
        raise EmbeddingError("Ollama returned embeddings of an unexpected shape")
    return [list(map(float, v)) for v in vectors]


def embed_documents(texts: Sequence[str], timeout: float = 900.0) -> list[list[float]]:
    return _embed([DOCUMENT_PREFIX + t for t in texts], timeout)


def embed_query(text: str, timeout: float = 30.0) -> list[float]:
    return _embed([QUERY_PREFIX + text], timeout)[0]


def code_document_text(title: str, description: str = "", parents: Sequence[str] = ()) -> str:
    """Text embedded for one code: its title, its parents' titles for context, a description."""
    parts = [title]
    if parents:
        parts.append("Part of: " + " > ".join(parents))
    if description and not description.startswith("See industry description"):
        # The opening sentences define the code; the rest is cross-references. Keeping the
        # text short also keeps CPU embedding time reasonable (~13k codes).
        parts.append(description[:400])
    return ". ".join(parts)
