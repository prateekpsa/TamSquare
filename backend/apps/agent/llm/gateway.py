"""The only module that talks to LLM providers (file_structure.md §2 rules).

Contract used by every caller (agent nodes, evidence extraction):

    gateway = get_gateway()
    spec = gateway.structured(
        "parse_question.v1",                 # apps/agent/llm/prompts/parse_question.v1.md
        {"question": question},             # template variables
        QuestionParse,                       # Pydantic schema the reply must validate against
        confidentiality="internal",          # public | internal | confidential
    )

Confidentiality routing: every level goes to the pinned OpenAI model (gpt-5.4-nano) first when
OPENAI_API_KEY is set, then local Ollama. `public`/`internal` may also use other configured hosted
models; `confidential` never uses any hosted model except the pinned OpenAI one.
Tests use FakeGateway (settings.LLM_GATEWAY_CLASS or the `fake_llm` fixture).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from collections import defaultdict, deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, TypeVar

from django.conf import settings
from django.core.cache import cache
from django.utils.module_loading import import_string
from pydantic import BaseModel, ValidationError

from apps.agent.llm.prompt_loader import Prompt, PromptError, render_prompt
from core.logging import get_logger

T = TypeVar("T", bound=BaseModel)

CONFIDENTIALITY_LEVELS = ("public", "internal", "confidential")


class LLMError(Exception):
    """The model was unreachable or never produced a valid reply."""


class LLMGateway(Protocol):
    def structured(
        self,
        prompt_id: str,
        variables: Mapping[str, Any],
        schema: type[T],
        *,
        confidentiality: str,
    ) -> T: ...

    @property
    def last_model(self) -> str:
        """Provider/model that served the most recent call (stored on Narrative.model_name)."""
        ...


@dataclass
class FakeCall:
    prompt_id: str
    variables: dict[str, Any]
    schema: type[BaseModel]
    confidentiality: str


@dataclass
class FakeGateway:
    """Deterministic gateway for tests.

    responses: prompt_id → list of replies, used in order (the last one repeats). A reply is a
    dict (validated with the schema), a BaseModel, a callable(variables) → dict, or an Exception
    instance to raise.
    """

    responses: dict[str, list[Any]] = field(default_factory=dict)
    calls: list[FakeCall] = field(default_factory=list)
    _queues: dict[str, deque[Any]] = field(default_factory=lambda: defaultdict(deque))
    last_model: str = "fake/test"

    def __post_init__(self) -> None:
        for prompt_id, replies in self.responses.items():
            self._queues[prompt_id].extend(replies)

    def add(self, prompt_id: str, *replies: Any) -> None:
        self._queues[prompt_id].extend(replies)

    def structured(
        self,
        prompt_id: str,
        variables: Mapping[str, Any],
        schema: type[T],
        *,
        confidentiality: str,
    ) -> T:
        if confidentiality not in CONFIDENTIALITY_LEVELS:
            raise ValueError(f"unknown confidentiality {confidentiality!r}")
        self.calls.append(FakeCall(prompt_id, dict(variables), schema, confidentiality))
        queue = self._queues.get(prompt_id)
        if not queue:
            raise LLMError(f"FakeGateway has no reply for {prompt_id}")
        reply = queue.popleft() if len(queue) > 1 else queue[0]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, Callable):  # type: ignore[arg-type]
            reply = reply(dict(variables))
        if isinstance(reply, BaseModel):
            return schema.model_validate(reply.model_dump())
        return schema.model_validate(reply)


_override: LLMGateway | None = None


def set_gateway(gateway: LLMGateway | None) -> None:
    """Install a gateway for this process (tests, CLI). None restores the configured one."""
    global _override
    _override = gateway


def get_gateway() -> LLMGateway:
    """The installed gateway, or the configured one wrapped in the reply cache."""
    if _override is not None:
        return _override
    path = getattr(settings, "LLM_GATEWAY_CLASS", "apps.agent.llm.gateway.LiteLLMGateway")
    cls: Callable[[], LLMGateway] = import_string(path)
    return CachingGateway(cls())


# --- Reply cache -----------------------------------------------------------------------------


def llm_cache_enabled() -> bool:
    """Master switch (LLM_CACHE_ENABLED) and a positive TTL (LLM_CACHE_TTL_SECONDS)."""
    return bool(getattr(settings, "LLM_CACHE_ENABLED", False)) and (
        int(getattr(settings, "LLM_CACHE_TTL_SECONDS", 0)) > 0
    )


class CachingGateway:
    """Reply cache around a gateway: the same request gets the same reply, so an analyst who
    re-runs a question gets the same answer unless the inputs (or the model) changed.

    The key hashes the model route, prompt id + file hash, the rendered prompt (so every
    variable) and the reply schema. Only the hash is used as a key; no prompt text, reply or
    secret is ever logged, and confidential requests never touch the cache (neither read nor
    write). Replies are stored as JSON and re-validated on a hit; a bad entry is a miss.
    """

    def __init__(self, inner: LLMGateway) -> None:
        self._inner = inner
        self._hit_model: str | None = None

    @property
    def last_model(self) -> str:
        return self._hit_model or self._inner.last_model

    def structured(
        self,
        prompt_id: str,
        variables: Mapping[str, Any],
        schema: type[T],
        *,
        confidentiality: str,
    ) -> T:
        self._hit_model = None
        key = None
        if confidentiality != "confidential" and llm_cache_enabled():
            key = self._key(prompt_id, variables, schema, confidentiality)
        if key is not None:
            hit = self._read(key, schema)
            if hit is not None:
                reply, model = hit
                self._hit_model = model
                log.info("llm_call", model=model, prompt_id=prompt_id, cache_hit=True)
                return reply
        reply = self._inner.structured(
            prompt_id, variables, schema, confidentiality=confidentiality
        )
        if key is not None:
            self._write(key, reply, self._inner.last_model)
        return reply

    def _key(
        self,
        prompt_id: str,
        variables: Mapping[str, Any],
        schema: type[BaseModel],
        confidentiality: str,
    ) -> str | None:
        describe = getattr(self._inner, "cache_material", None)
        try:
            if describe is not None:
                material = describe(prompt_id, variables, schema, confidentiality)
            else:  # gateways without prompt files (tests): the raw request
                material = {
                    "gateway": type(self._inner).__name__,
                    "prompt_id": prompt_id,
                    "variables": dict(variables),
                    "schema": schema.model_json_schema(),
                }
            if material is None:
                return None
            payload = json.dumps(material, sort_keys=True, default=str, ensure_ascii=False)
        except Exception:  # an uncacheable request is simply not cached
            return None
        return f"llm:reply:v1:{hashlib.sha256(payload.encode()).hexdigest()}"

    @staticmethod
    def _read(key: str, schema: type[T]) -> tuple[T, str] | None:
        try:
            stored = cache.get(key)
            if not isinstance(stored, dict):
                return None
            return schema.model_validate_json(stored["reply"]), str(stored["model"])
        except Exception as exc:  # cache outage or an entry that no longer validates
            log.warning("llm_cache_error", op="get", error=type(exc).__name__)
            return None

    @staticmethod
    def _write(key: str, reply: BaseModel, model: str) -> None:
        try:
            ttl = int(getattr(settings, "LLM_CACHE_TTL_SECONDS", 0))
            cache.set(key, {"reply": reply.model_dump_json(), "model": model}, timeout=ttl)
        except Exception as exc:
            log.warning("llm_cache_error", op="set", error=type(exc).__name__)


# --- LiteLLM implementation ------------------------------------------------------------------

# Hosted provider prefix → environment variable holding its key. A hosted model is used only
# when its key is set; unknown providers are never used.
HOSTED_KEY_ENV: dict[str, str] = {
    "groq": "GROQ_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}
# security.md §7.1: Gemini's free tier trains on inputs, so it serves `public` estimates only.
PUBLIC_ONLY_PROVIDERS = frozenset({"gemini"})
LOCAL_PROVIDER = "ollama_chat"
OPENAI_PROVIDER = "openai"
_LOCAL_PREFIXES = ("ollama_chat/", "ollama/")
_MAX_ECHOED_REPLY = 4000
_LITELLM_LOGGERS = ("LiteLLM", "LiteLLM Router", "LiteLLM Proxy")

log = get_logger(__name__)


@dataclass(frozen=True)
class ModelRoute:
    model: str  # LiteLLM model string, e.g. "ollama_chat/llama3.1:8b" or "groq/llama-3.3-70b"
    local: bool
    api_base: str | None = None


def _litellm() -> Any:
    """Import LiteLLM lazily and quietly (this is the only module allowed to import it)."""
    # Use the bundled model cost map instead of fetching it from GitHub on import.
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    import litellm

    litellm.suppress_debug_info = True
    for name in _LITELLM_LOGGERS:  # LiteLLM's debug logs include full prompts
        logging.getLogger(name).setLevel(logging.WARNING)
    return litellm


def local_route() -> ModelRoute:
    """The local Ollama model. Always prefixed with the Ollama provider, whatever the setting."""
    name = str(getattr(settings, "OLLAMA_CHAT_MODEL", "llama3.1:8b"))
    for prefix in _LOCAL_PREFIXES:
        if name.startswith(prefix):
            name = name[len(prefix) :]
    base = str(getattr(settings, "OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")
    return ModelRoute(model=f"{LOCAL_PROVIDER}/{name}", local=True, api_base=base)


def openai_route() -> ModelRoute | None:
    """The pinned OpenAI model, when its key is set and the model is on the allow-list."""
    if not getattr(settings, "OPENAI_API_KEY", ""):
        return None
    name = str(getattr(settings, "OPENAI_MODEL", "")).strip().removeprefix(f"{OPENAI_PROVIDER}/")
    allowed = tuple(getattr(settings, "OPENAI_ALLOWED_MODELS", ()))
    if name not in allowed:
        log.warning("openai_model_not_allowed", model=name, allowed=list(allowed))
        return None
    return ModelRoute(model=f"{OPENAI_PROVIDER}/{name}", local=False)


def hosted_routes(confidentiality: str) -> list[ModelRoute]:
    """Configured hosted models allowed for this level whose key is present, in order."""
    routes: list[ModelRoute] = []
    primary = openai_route()
    if primary is not None:
        routes.append(primary)
    if confidentiality == "confidential":
        return routes  # the pinned OpenAI model only; no other hosted provider
    for entry in getattr(settings, "LLM_HOSTED_MODELS", []) or []:
        model = str(entry).strip()
        provider = model.split("/", 1)[0]
        key_env = HOSTED_KEY_ENV.get(provider)
        if key_env is None or "/" not in model:
            continue  # unknown provider (or a local one) is never treated as hosted
        if provider == OPENAI_PROVIDER:
            continue  # OpenAI is only ever the pinned model from openai_route()
        if provider in PUBLIC_ONLY_PROVIDERS and confidentiality != "public":
            continue
        if not os.environ.get(key_env):
            continue
        routes.append(ModelRoute(model=model, local=False))
    return routes


def routes_for(confidentiality: str) -> list[ModelRoute]:
    if confidentiality not in CONFIDENTIALITY_LEVELS:
        raise ValueError(f"unknown confidentiality {confidentiality!r}")
    return [*hosted_routes(confidentiality), local_route()]


def _strip_titles(node: Any) -> Any:
    if isinstance(node, dict):
        return {
            k: _strip_titles(v)
            for k, v in node.items()
            if not (k == "title" and isinstance(v, str))
        }
    if isinstance(node, list):
        return [_strip_titles(v) for v in node]
    return node


def _compact_schema(json_schema: dict[str, Any]) -> str:
    """The schema for the system prompt: no titles, no whitespace (fewer prompt tokens)."""
    return json.dumps(_strip_titles(json_schema), ensure_ascii=False, separators=(",", ":"))


def _supports_schema(litellm: Any, model: str) -> bool:
    try:
        return bool(litellm.supports_response_schema(model=model))
    except Exception:  # unknown model in the cost map
        return False


def _strip_fences(content: str) -> str:
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    return text.strip()


def _describe_errors(exc: ValidationError) -> str:
    """Validation errors without input values (they may contain untrusted text)."""
    lines = []
    for err in exc.errors(include_url=False, include_input=False, include_context=False)[:20]:
        loc = ".".join(str(part) for part in err["loc"]) or "(root)"
        lines.append(f"- {loc}: {err['msg']}")
    return "\n".join(lines)


def _openai_cost_usd(usage: Any) -> float | None:
    """Cost of one OpenAI call from its token usage and the per-million-token prices."""
    if usage is None:
        return None
    prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    details = getattr(usage, "prompt_tokens_details", None)
    cached = min(int(getattr(details, "cached_tokens", 0) or 0), prompt_tokens)
    cost = (
        (prompt_tokens - cached) * float(settings.OPENAI_MODEL_INPUT_PER_MTOK)
        + cached * float(settings.OPENAI_MODEL_CACHED_INPUT_PER_MTOK)
        + completion_tokens * float(settings.OPENAI_MODEL_OUTPUT_PER_MTOK)
    ) / 1_000_000
    return round(cost, 6)


_SAMPLING_PARAMS = ("temperature", "seed")


def _rejects_sampling_params(exc: Exception) -> bool:
    """A 400-style refusal that names temperature or seed (some models only take defaults)."""
    if type(exc).__name__ not in {"BadRequestError", "UnsupportedParamsError"}:
        return False
    text = str(exc).lower()
    return any(name in text for name in _SAMPLING_PARAMS)


class _TransportError(Exception):
    """The provider could not be reached or refused the call."""


class LiteLLMGateway:
    """LiteLLM implementation with confidentiality routing (security.md §7.1–7.2)."""

    def __init__(self, *, prompt_dir: Path | None = None) -> None:
        self._prompt_dir = prompt_dir
        self._last_model = ""

    @property
    def last_model(self) -> str:
        return self._last_model

    def cache_material(
        self,
        prompt_id: str,
        variables: Mapping[str, Any],
        schema: type[BaseModel],
        confidentiality: str,
    ) -> dict[str, Any] | None:
        """What determines a reply, for the cache key (no secrets: model names, the rendered
        prompt and sampling settings). None when the prompt cannot be rendered."""
        try:
            rendered = render_prompt(prompt_id, variables, prompt_dir=self._prompt_dir)
        except PromptError:
            return None
        return {
            "routes": [route.model for route in routes_for(confidentiality)],
            "prompt_id": rendered.prompt.id,
            "prompt_sha256": rendered.prompt.sha256,
            "system": rendered.system,
            "user": rendered.user,
            "schema": _compact_schema(schema.model_json_schema()),
            "seed": int(getattr(settings, "LLM_SEED", 0)),
            "reasoning_effort": str(getattr(settings, "OPENAI_REASONING_EFFORT", "none")),
        }

    def structured(
        self,
        prompt_id: str,
        variables: Mapping[str, Any],
        schema: type[T],
        *,
        confidentiality: str,
    ) -> T:
        routes = routes_for(confidentiality)
        try:
            rendered = render_prompt(prompt_id, variables, prompt_dir=self._prompt_dir)
        except PromptError as exc:
            raise LLMError(str(exc)) from exc
        json_schema = schema.model_json_schema()
        system = (
            f"{rendered.system}\n\nReply with a single JSON object only, matching this JSON "
            f"schema:\n{_compact_schema(json_schema)}"
        )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": rendered.user},
        ]
        failures: list[str] = []
        for route in routes:
            if confidentiality == "confidential" and not (route.local or route == openai_route()):
                # defence in depth: only local Ollama or the pinned OpenAI model
                raise LLMError(
                    "confidential prompts may only use Ollama or the pinned OpenAI model"
                )
            try:
                return self._run(route, rendered.prompt, messages, schema, json_schema)
            except _TransportError as exc:
                failures.append(f"{route.model}: {exc}")
                continue
        raise LLMError(f"no model could serve {prompt_id}: {'; '.join(failures)}")

    def _run(
        self,
        route: ModelRoute,
        prompt: Prompt,
        messages: list[dict[str, str]],
        schema: type[T],
        json_schema: dict[str, Any],
    ) -> T:
        content = self._complete(route, prompt, messages, schema, json_schema, attempt=1)
        try:
            return schema.model_validate_json(_strip_fences(content))
        except ValidationError as exc:
            log.warning(
                "llm_reply_invalid",
                model=route.model,
                prompt_id=prompt.id,
                error_count=exc.error_count(),
            )
            retry = [
                *messages,
                {"role": "assistant", "content": content[:_MAX_ECHOED_REPLY]},
                {
                    "role": "user",
                    "content": "Your reply did not match the JSON schema:\n"
                    f"{_describe_errors(exc)}\n"
                    "Reply again with only a corrected JSON object.",
                },
            ]
        content = self._complete(route, prompt, retry, schema, json_schema, attempt=2)
        try:
            return schema.model_validate_json(_strip_fences(content))
        except ValidationError as exc:
            log.warning(
                "llm_reply_invalid",
                model=route.model,
                prompt_id=prompt.id,
                error_count=exc.error_count(),
                attempt=2,
            )
            raise LLMError(
                f"{prompt.id}: {route.model} returned an invalid reply twice "
                f"({exc.error_count()} errors)"
            ) from None

    def _complete(
        self,
        route: ModelRoute,
        prompt: Prompt,
        messages: list[dict[str, str]],
        schema: type[BaseModel],
        json_schema: dict[str, Any],
        *,
        attempt: int,
    ) -> str:
        litellm = _litellm()
        kwargs: dict[str, Any] = {
            "model": route.model,
            "messages": messages,
            "temperature": 0,
            "seed": int(getattr(settings, "LLM_SEED", 0)),
            "timeout": float(getattr(settings, "LLM_TIMEOUT_SECONDS", 300)),
            "num_retries": 0,
            "drop_params": True,  # drops seed etc. where a provider does not support them
        }
        if route.local:
            kwargs["api_base"] = route.api_base
            # Ollama's default context (2k-4k tokens) silently truncates longer prompts.
            kwargs["num_ctx"] = int(getattr(settings, "OLLAMA_NUM_CTX", 8192))
        is_openai = route.model.startswith(f"{OPENAI_PROVIDER}/")
        if is_openai:
            kwargs["api_key"] = settings.OPENAI_API_KEY
            kwargs["timeout"] = float(getattr(settings, "OPENAI_TIMEOUT_SECONDS", 120))
            kwargs["reasoning_effort"] = str(getattr(settings, "OPENAI_REASONING_EFFORT", "none"))
        if route.local or _supports_schema(litellm, route.model):
            # Ollama turns this into its `format` (structured output) parameter.
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": json_schema},
            }
        else:
            kwargs["response_format"] = {"type": "json_object"}

        started = time.monotonic()
        try:
            try:
                response = litellm.completion(**kwargs)
            except Exception as exc:
                if not _rejects_sampling_params(exc):
                    raise
                # The model refuses fixed sampling settings: ask again without them.
                log.info("llm_sampling_params_dropped", model=route.model, prompt_id=prompt.id)
                for name in _SAMPLING_PARAMS:
                    kwargs.pop(name, None)
                response = litellm.completion(**kwargs)
        except Exception as exc:  # provider/network failure; message may echo the request
            latency_ms = int((time.monotonic() - started) * 1000)
            log.warning(
                "llm_call_failed",
                model=route.model,
                prompt_id=prompt.id,
                prompt_sha256=prompt.sha256,
                attempt=attempt,
                latency_ms=latency_ms,
                error=type(exc).__name__,
            )
            raise _TransportError(type(exc).__name__) from exc
        latency_ms = int((time.monotonic() - started) * 1000)
        usage = getattr(response, "usage", None)
        self._last_model = route.model
        log.info(
            "llm_call",
            model=route.model,
            prompt_id=prompt.id,
            prompt_sha256=prompt.sha256,
            cache_hit=False,
            attempt=attempt,
            latency_ms=latency_ms,
            prompt_tokens=getattr(usage, "prompt_tokens", None),
            completion_tokens=getattr(usage, "completion_tokens", None),
            cost_usd=_openai_cost_usd(usage) if is_openai else None,
        )
        try:
            content = response.choices[0].message.content
        except (AttributeError, IndexError):
            content = None
        return content if isinstance(content, str) else ""
