"""Ollama embedding client, pgvector search (with keyword fallback) and the embed_codes command.

No test touches the network: httpx.post, embed_query and embed_documents are monkeypatched.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from io import StringIO
from typing import Any

import httpx
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.taxonomy import embeddings, services
from apps.taxonomy.embeddings import EmbeddingError, code_document_text
from apps.taxonomy.management.commands import embed_codes
from apps.taxonomy.models import EMBEDDING_DIMENSIONS, ClassificationSystem, IndustryCode


def unit(axis: int, scale: float = 1.0) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[axis] = scale
    return vector


def mix(a: float, b: float) -> list[float]:
    """a·e0 + b·e1: cosine similarity with e0 is a / sqrt(a² + b²)."""
    vector = unit(0, a)
    vector[1] = b
    return vector


# --- embeddings.py ---------------------------------------------------------------------------


class FakeOllama:
    def __init__(self, *, status: int = 200, dims: int = EMBEDDING_DIMENSIONS, extra: int = 0):
        self.status, self.dims, self.extra = status, dims, extra
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, url: str, *, json: dict[str, Any], timeout: float) -> httpx.Response:
        self.calls.append((url, json))
        count = len(json["input"]) + self.extra
        body = {"embeddings": [[0.5] * self.dims for _ in range(count)]}
        return httpx.Response(self.status, json=body, request=httpx.Request("POST", url))


@pytest.fixture
def ollama(monkeypatch: pytest.MonkeyPatch, settings: Any) -> FakeOllama:
    settings.OLLAMA_BASE_URL = "http://ollama.test:11434/"
    settings.OLLAMA_EMBED_MODEL = "nomic-embed-text"
    fake = FakeOllama()
    monkeypatch.setattr(embeddings.httpx, "post", fake)
    return fake


def test_embed_documents_and_query_send_prefixed_inputs(ollama: FakeOllama) -> None:
    docs = embeddings.embed_documents(["Dairy farming", "Software publishing"])
    query = embeddings.embed_query("milk producers")
    assert len(docs) == 2 and all(len(v) == EMBEDDING_DIMENSIONS for v in docs)
    assert len(query) == EMBEDDING_DIMENSIONS and query[0] == 0.5
    (doc_url, doc_body), (query_url, query_body) = ollama.calls
    assert doc_url == query_url == "http://ollama.test:11434/api/embed"
    assert doc_body == {
        "model": "nomic-embed-text",
        "input": ["search_document: Dairy farming", "search_document: Software publishing"],
    }
    assert query_body == {"model": "nomic-embed-text", "input": ["search_query: milk producers"]}


@pytest.mark.parametrize(
    "fake",
    [FakeOllama(dims=EMBEDDING_DIMENSIONS - 1), FakeOllama(extra=1), FakeOllama(status=500)],
    ids=["wrong-dimension", "wrong-count", "http-500"],
)
def test_bad_responses_raise_embedding_error(
    ollama: FakeOllama, monkeypatch: pytest.MonkeyPatch, fake: FakeOllama
) -> None:
    monkeypatch.setattr(embeddings.httpx, "post", fake)
    with pytest.raises(EmbeddingError):
        embeddings.embed_documents(["a", "b"])


def test_connection_error_raises_embedding_error(
    ollama: FakeOllama, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(url: str, **kwargs: Any) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(embeddings.httpx, "post", refuse)
    with pytest.raises(EmbeddingError, match="ConnectError"):
        embeddings.embed_query("anything")


def test_code_document_text() -> None:
    assert code_document_text("Dairy", "", ["Agriculture", "Livestock"]) == (
        "Dairy. Part of: Agriculture > Livestock"
    )
    assert code_document_text("Dairy", "See industry description for 1121.") == "Dairy"
    text = code_document_text("Dairy", "x" * 1000)
    assert text == "Dairy. " + "x" * 400


# --- pgvector search ---------------------------------------------------------------------------


def make_system(slug: str) -> ClassificationSystem:
    return ClassificationSystem.objects.create(
        slug=slug, name=slug.upper(), version="1", source_url="https://example.org/" + slug
    )


def make_code(
    system: ClassificationSystem,
    code: str,
    title: str,
    embedding: list[float] | None = None,
    parent: IndustryCode | None = None,
    description: str = "",
) -> IndustryCode:
    level = 1 if parent is None else parent.level + 1
    return IndustryCode.objects.create(
        system=system,
        code=code,
        title=title,
        description=description,
        level=level,
        parent=parent,
        embedding=embedding,
    )


@pytest.fixture
def embedded(db: None) -> None:
    alpha, beta = make_system("alpha"), make_system("beta")
    make_code(alpha, "A1", "Exact match", unit(0))
    make_code(alpha, "A2", "Close match", mix(0.8, 0.6))  # cosine 0.8
    make_code(alpha, "A3", "Orthogonal", unit(1))  # cosine 0
    make_code(alpha, "A4", "Opposite", unit(0, -1.0))  # cosine -1, clamped to 0
    make_code(beta, "B1", "Other system exact match", unit(0))


def fake_query(calls: list[str]) -> Any:
    def embed(text: str, timeout: float = 30.0) -> list[float]:
        calls.append(text)
        return unit(0)

    return embed


def test_vector_search_ranks_nearest_first(embedded: None, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(services, "embed_query", fake_query(calls))
    matches = services.search_codes("  dairy farming  ", system="alpha")
    assert calls == ["dairy farming"]
    assert [m.code.code for m in matches] == ["A1", "A2", "A3", "A4"]
    assert {m.method for m in matches} == {"vector"}
    scores = [m.score for m in matches]
    assert scores == sorted(scores, reverse=True)
    assert all(Decimal(0) <= s <= Decimal(1) for s in scores)
    assert scores[:2] == [Decimal("1.000"), Decimal("0.800")] and scores[3] == Decimal(0)

    top = services.search_codes("dairy", limit=2)  # both systems
    assert len(top) == 2 and {m.code.code for m in top} == {"A1", "B1"}
    assert [m.code.code for m in services.search_codes("dairy", system="beta")] == ["B1"]


def test_falls_back_to_text_when_scope_has_no_embeddings(
    embedded: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    gamma = make_system("gamma")
    make_code(gamma, "G1", "Dairy cattle farming")
    calls: list[str] = []
    monkeypatch.setattr(services, "embed_query", fake_query(calls))
    matches = services.search_codes("dairy farming", system="gamma")
    assert [(m.code.code, m.method) for m in matches] == [("G1", "text")]
    assert calls == []


def test_falls_back_to_text_when_embedding_fails(
    embedded: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(text: str, timeout: float = 30.0) -> list[float]:
        raise EmbeddingError("Ollama embedding failed: ConnectError")

    monkeypatch.setattr(services, "embed_query", broken)
    matches = services.search_codes("close match", system="alpha")
    assert matches and {m.method for m in matches} == {"text"}
    assert matches[0].code.code == "A2"


# --- embed_codes command ----------------------------------------------------------------------


class FakeEmbedder:
    def __init__(self) -> None:
        self.batches: list[list[str]] = []

    def __call__(self, texts: Sequence[str], timeout: float = 900.0) -> list[list[float]]:
        self.batches.append(list(texts))
        return [unit(i) for i in range(len(texts))]

    @property
    def texts(self) -> list[str]:
        return [t for batch in self.batches for t in batch]


@pytest.fixture
def embedder(db: None, monkeypatch: pytest.MonkeyPatch) -> FakeEmbedder:
    fake = FakeEmbedder()
    monkeypatch.setattr(embed_codes, "embed_documents", fake)
    alpha, beta = make_system("alpha"), make_system("beta")
    root = make_code(alpha, "A", "Agriculture")
    mid = make_code(alpha, "A01", "Livestock", parent=root)
    make_code(alpha, "A011", "Dairy cattle", parent=mid, description="Raising cows for milk.")
    make_code(beta, "B", "Software")
    return fake


def run(*args: str) -> str:
    out = StringIO()
    call_command("embed_codes", *args, stdout=out)
    return out.getvalue()


def test_embeds_all_codes_with_parent_context(embedder: FakeEmbedder) -> None:
    output = run("--batch-size", "2")
    assert [len(b) for b in embedder.batches] == [2, 2]
    assert "Embedded 4 codes." in output
    assert not IndustryCode.objects.filter(embedding__isnull=True).exists()
    assert "Dairy cattle. Part of: Agriculture > Livestock. Raising cows for milk." in (
        embedder.texts
    )
    assert "Nothing to embed." in run()
    assert len(embedder.batches) == 2  # nothing sent on the second run


def test_resume_skips_embedded_codes_and_force_redoes_all(embedder: FakeEmbedder) -> None:
    IndustryCode.objects.filter(code__in=["A", "B"]).update(embedding=unit(5))
    run()
    assert [t.split(".")[0] for t in embedder.texts] == ["Livestock", "Dairy cattle"]
    embedder.batches.clear()
    run("--force")
    assert len(embedder.texts) == 4


def test_system_filter(embedder: FakeEmbedder) -> None:
    run("--system", "beta")
    assert embedder.texts == ["Software"]
    assert list(
        IndustryCode.objects.filter(embedding__isnull=False).values_list("code", flat=True)
    ) == ["B"]


def test_embedding_error_becomes_command_error(
    embedder: FakeEmbedder, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(texts: Sequence[str], timeout: float = 900.0) -> list[list[float]]:
        raise EmbeddingError("Ollama embedding failed: ConnectError")

    monkeypatch.setattr(embed_codes, "embed_documents", broken)
    with pytest.raises(CommandError, match="Is Ollama running"):
        run()
