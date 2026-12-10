"""Checks that the local development services are up and configured.

Run with (PowerShell):
    $env:TAMSQUARE_SERVICE_TESTS = "1"; py -3.12 -m uv run pytest tests/test_local_services.py
These never migrate the database (see config/settings/base.py).
"""

import httpx
import psycopg
import pytest
import redis
from django.conf import settings

pytestmark = pytest.mark.services


def _dsn() -> str:
    db = settings.DATABASES["default"]
    return (
        f"host={db['HOST']} port={db['PORT']} dbname={db['NAME']} "
        f"user={db['USER']} password={db['PASSWORD']}"
    )


def test_postgres_is_16_with_pgvector_and_citext() -> None:
    with psycopg.connect(_dsn(), connect_timeout=5) as conn:
        row = conn.execute("SHOW server_version").fetchone()
        assert row is not None
        version = row[0]
        extensions = {row[0] for row in conn.execute("SELECT extname FROM pg_extension").fetchall()}
    assert version.startswith("16")
    assert {"vector", "citext"} <= extensions


def test_redis_answers() -> None:
    client = redis.Redis.from_url(settings.REDIS_URL, socket_timeout=5)
    assert client.ping() is True


def test_ollama_has_required_models() -> None:
    response = httpx.get(f"{settings.OLLAMA_BASE_URL}/api/tags", timeout=5)
    response.raise_for_status()
    names = {m["name"].removesuffix(":latest") for m in response.json()["models"]}
    assert settings.OLLAMA_CHAT_MODEL.removesuffix(":latest") in names
    assert settings.OLLAMA_EMBED_MODEL.removesuffix(":latest") in names


def test_ollama_embedding_is_768_dimensions() -> None:
    # database_schema.md: taxonomy_industrycode.embedding is VECTOR(768)
    response = httpx.post(
        f"{settings.OLLAMA_BASE_URL}/api/embed",
        json={"model": settings.OLLAMA_EMBED_MODEL, "input": "veterinary services"},
        timeout=60,
    )
    response.raise_for_status()
    assert len(response.json()["embeddings"][0]) == 768


def test_searxng_returns_json() -> None:
    response = httpx.get(
        f"{settings.SEARXNG_BASE_URL}/search",
        params={"q": "veterinary software", "format": "json"},
        timeout=20,
    )
    assert response.status_code == 200
    assert "results" in response.json()
