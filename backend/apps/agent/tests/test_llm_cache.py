"""LLM reply cache: hit/miss, switch off, confidential never cached, key follows the inputs."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from django.core.cache import cache
from pydantic import BaseModel

from apps.agent.llm import gateway as gw
from apps.agent.llm.prompt_loader import clear_cache
from apps.agent.llm.schemas import EvidenceQueries

PROMPT = """---
id: echo_test.v1
description: tiny prompt for cache tests
---
## system
Answer briefly.
## user
Topic: {{topic}}
"""


class Echo(BaseModel):
    answer: str


@pytest.fixture(autouse=True)
def _enabled(settings: Any) -> Iterator[None]:
    cache.clear()
    settings.LLM_CACHE_ENABLED = True
    settings.LLM_CACHE_TTL_SECONDS = 3600
    yield
    cache.clear()


def _gateway() -> tuple[gw.CachingGateway, gw.FakeGateway]:
    fake = gw.FakeGateway(
        responses={"p.v1": [{"queries": ["one"]}, {"queries": ["two"]}, {"queries": ["three"]}]}
    )
    return gw.CachingGateway(fake), fake


def _ask(
    gateway: gw.CachingGateway, topic: str = "bikes", confidentiality: str = "internal"
) -> list[str]:
    reply = gateway.structured(
        "p.v1", {"topic": topic}, EvidenceQueries, confidentiality=confidentiality
    )
    return reply.queries


def test_second_identical_call_is_served_from_cache() -> None:
    gateway, fake = _gateway()
    assert _ask(gateway) == ["one"]
    assert _ask(gateway) == ["one"]  # the fake would have said "two"
    assert len(fake.calls) == 1
    assert gateway.last_model == "fake/test"


def test_cache_is_shared_between_gateway_instances() -> None:
    first, fake = _gateway()
    _ask(first)
    second = gw.CachingGateway(fake)
    assert _ask(second) == ["one"]
    assert len(fake.calls) == 1


def test_key_changes_when_variables_change() -> None:
    gateway, fake = _gateway()
    assert _ask(gateway, "bikes") == ["one"]
    assert _ask(gateway, "tractors") == ["two"]
    assert _ask(gateway, "bikes") == ["one"]
    assert len(fake.calls) == 2


def test_key_changes_with_prompt_and_schema() -> None:
    fake = gw.FakeGateway(responses={"a.v1": [{"queries": ["a"]}], "b.v1": [{"queries": ["b"]}]})
    gateway = gw.CachingGateway(fake)
    vars_: dict[str, Any] = {"topic": "x"}
    assert gateway.structured("a.v1", vars_, EvidenceQueries, confidentiality="internal")
    assert gateway.structured("b.v1", vars_, EvidenceQueries, confidentiality="internal")
    assert len(fake.calls) == 2


def test_confidential_is_never_read_or_written() -> None:
    gateway, fake = _gateway()
    assert _ask(gateway, confidentiality="confidential") == ["one"]
    assert _ask(gateway, confidentiality="confidential") == ["two"]
    assert len(fake.calls) == 2
    # nothing was stored: an internal call with the same variables misses too
    assert _ask(gateway, confidentiality="internal") == ["three"]
    assert len(fake.calls) == 3


def test_confidential_never_reads_an_entry_written_by_internal() -> None:
    gateway, fake = _gateway()
    assert _ask(gateway, confidentiality="internal") == ["one"]
    assert _ask(gateway, confidentiality="confidential") == ["two"]
    assert len(fake.calls) == 2


def test_switch_off_skips_reads_and_writes(settings: Any) -> None:
    settings.LLM_CACHE_ENABLED = False
    gateway, fake = _gateway()
    assert _ask(gateway) == ["one"]
    assert _ask(gateway) == ["two"]
    settings.LLM_CACHE_ENABLED = True
    assert _ask(gateway) == ["three"]  # nothing was stored while off
    assert len(fake.calls) == 3


def test_ttl_zero_disables(settings: Any) -> None:
    settings.LLM_CACHE_TTL_SECONDS = 0
    gateway, fake = _gateway()
    _ask(gateway)
    _ask(gateway)
    assert len(fake.calls) == 2


def test_errors_are_not_cached() -> None:
    fake = gw.FakeGateway(responses={"p.v1": [gw.LLMError("down"), {"queries": ["ok"]}]})
    gateway = gw.CachingGateway(fake)
    with pytest.raises(gw.LLMError):
        _ask(gateway)
    assert _ask(gateway) == ["ok"]
    assert _ask(gateway) == ["ok"]
    assert len(fake.calls) == 2


def test_an_entry_that_no_longer_validates_is_a_miss() -> None:
    gateway, _fake = _gateway()
    _ask(gateway)
    (key,) = [k for k in _keys()]
    cache.set(key, {"reply": '{"queries": []}', "model": "x"}, timeout=60)  # min_length=1
    assert _ask(gateway) == ["two"]


def test_hit_is_logged_without_content(capsys: pytest.CaptureFixture[str]) -> None:
    from core.logging import configure_logging

    configure_logging(json_logs=False, level="INFO")
    try:
        gateway, _ = _gateway()
        _ask(gateway, "secret-topic-zz")
        _ask(gateway, "secret-topic-zz")
        out = capsys.readouterr()
        text = out.out + out.err
        assert "cache_hit=True" in text
        assert "secret-topic-zz" not in text
        assert "one" not in text.replace("llm_call", "")
    finally:
        configure_logging(json_logs=False, level="WARNING")


def _keys() -> list[str]:
    """The reply-cache keys currently stored (LocMemCache internals)."""
    return [k.split(":", 2)[2] for k in cache._cache if "llm:reply:v1:" in k]  # type: ignore[attr-defined]


# --- LiteLLMGateway key material ---------------------------------------------------------------


@pytest.fixture
def prompt_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "prompts"
    folder.mkdir()
    (folder / "echo_test.v1.md").write_text(PROMPT, encoding="utf-8")
    clear_cache()
    return folder


def test_litellm_material_follows_prompt_variables_model_and_has_no_secret(
    prompt_dir: Path, settings: Any
) -> None:
    settings.OPENAI_API_KEY = "sk-test-secret-value"
    settings.OPENAI_MODEL = "gpt-5.4-nano"
    gateway = gw.LiteLLMGateway(prompt_dir=prompt_dir)

    def material(topic: str, level: str = "internal") -> dict[str, Any]:
        found = gateway.cache_material("echo_test.v1", {"topic": topic}, Echo, level)
        assert found is not None
        return found

    base = material("bikes")
    assert base == material("bikes")
    assert material("tractors") != base
    assert "sk-test-secret-value" not in str(base)
    assert base["routes"][0] == "openai/gpt-5.4-nano"
    settings.OPENAI_API_KEY = ""
    assert material("bikes")["routes"] != base["routes"]  # another model serves → another key
    assert gateway.cache_material("missing.v1", {"topic": "x"}, Echo, "internal") is None


def test_get_gateway_wraps_the_configured_class_but_not_an_override() -> None:
    assert isinstance(gw.get_gateway(), gw.CachingGateway)
    fake = gw.FakeGateway()
    gw.set_gateway(fake)
    try:
        assert gw.get_gateway() is fake
    finally:
        gw.set_gateway(None)


# --- sampling parameters ------------------------------------------------------------------------


class BadRequestError(Exception):
    """Same class name as the provider SDK's refusal, which is what the fallback looks at."""


def _completion(monkeypatch: pytest.MonkeyPatch, *replies: Any) -> list[dict[str, Any]]:
    from types import SimpleNamespace

    calls: list[dict[str, Any]] = []
    queue = list(replies)

    def fake(**kwargs: Any) -> Any:
        calls.append(dict(kwargs))
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        message = SimpleNamespace(content=reply)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=SimpleNamespace())

    monkeypatch.setattr(gw._litellm(), "completion", fake)
    return calls


def test_model_rejecting_sampling_params_is_asked_again_without_them(
    monkeypatch: pytest.MonkeyPatch, prompt_dir: Path
) -> None:
    calls = _completion(
        monkeypatch,
        BadRequestError("Unsupported value: 'temperature' does not support 0"),
        '{"answer": "ok"}',
    )
    gateway = gw.LiteLLMGateway(prompt_dir=prompt_dir)
    reply = gateway.structured("echo_test.v1", {"topic": "x"}, Echo, confidentiality="internal")
    assert reply.answer == "ok"
    assert "temperature" in calls[0] and "seed" in calls[0]
    assert len(calls) == 2
    assert "temperature" not in calls[1] and "seed" not in calls[1]


def test_other_errors_do_not_trigger_the_sampling_fallback(
    monkeypatch: pytest.MonkeyPatch, prompt_dir: Path, settings: Any
) -> None:
    settings.OPENAI_API_KEY = ""
    calls = _completion(monkeypatch, BadRequestError("invalid api key"))
    gateway = gw.LiteLLMGateway(prompt_dir=prompt_dir)
    with pytest.raises(gw.LLMError):
        gateway.structured("echo_test.v1", {"topic": "x"}, Echo, confidentiality="internal")
    assert len(calls) == 1
