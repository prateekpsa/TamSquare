"""Shared pytest fixtures (loaded from the root conftest)."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.auth.cookies import ACCESS_COOKIE
from apps.accounts.models import User
from core.redaction import reset_secret_cache
from tests.factories import UserFactory

# Placeholder keys so connectors can build requests in CI (cassettes are matched without keys).
_TEST_KEYS = {
    "CENSUS_API_KEY": "test-census-key-0000",
    "BEA_USER_ID": "test-bea-userid-0000",
    "DATA_COMMONS_API_KEY": "test-datacommons-key-0000",
    "SEC_USER_AGENT": "TamSquare-tests/0.1 tests@example.org",
}


@pytest.fixture(autouse=True)
def _isolation(settings: Any, tmp_path: Path) -> Iterator[None]:
    """Fresh throttle counters and a private storage folder for every test."""
    cache.clear()
    settings.STORAGE_LOCAL_ROOT = tmp_path / "storage"
    yield
    cache.clear()


@pytest.fixture
def api_keys(monkeypatch: pytest.MonkeyPatch, settings: Any) -> None:
    for name, value in _TEST_KEYS.items():
        if not os.environ.get(name) or "example.com" in os.environ.get(name, ""):
            monkeypatch.setenv(name, value)
    settings.SEC_USER_AGENT = os.environ["SEC_USER_AGENT"]
    reset_secret_cache()


@pytest.fixture
def sources(db: None) -> None:
    call_command("sync_sources", verbosity=0)


@pytest.fixture
def make_user(db: None) -> Callable[..., User]:
    def make(role: str = "viewer", **kwargs: Any) -> User:
        user: User = UserFactory.create(role=role, **kwargs)
        return user

    return make


@pytest.fixture
def viewer(make_user: Callable[..., User]) -> User:
    return make_user("viewer")


@pytest.fixture
def analyst(make_user: Callable[..., User]) -> User:
    return make_user("analyst")


@pytest.fixture
def admin_user(make_user: Callable[..., User]) -> User:
    return make_user("admin", is_staff=True)


@pytest.fixture
def client_for() -> Callable[[User | None], APIClient]:
    """APIClient signed in through the real cookie mechanism, with CSRF checks on."""

    def build(user: User | None) -> APIClient:
        client = APIClient(enforce_csrf_checks=True)
        if user is not None:
            client.cookies[ACCESS_COOKIE] = str(RefreshToken.for_user(user).access_token)
        return client

    return build


def csrf_token(client: APIClient) -> str:
    """Fetch the CSRF cookie the way the web app does, and return its value."""
    response = client.get("/api/v1/auth/csrf")
    assert response.status_code == 204
    return str(client.cookies["csrftoken"].value)


@pytest.fixture
def fake_llm() -> Iterator[Any]:
    """Deterministic LLM: add replies with fake_llm.add("prompt_id.v1", {...})."""
    from apps.agent.llm.gateway import FakeGateway, set_gateway

    gateway = FakeGateway()
    set_gateway(gateway)
    yield gateway
    set_gateway(None)
