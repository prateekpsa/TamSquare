"""Versioned prompt files and their rendering (security.md §7.2).

A prompt lives in apps/agent/llm/prompts/<prompt_id>.md:

    ---
    id: parse_question.v1
    description: one line
    ---
    ## system
    ...instructions...
    ## user
    ...text with {{variable}} placeholders...

Rendering substitutes `{{name}}` placeholders (non-strings are JSON-encoded). Variables whose
name starts with `untrusted_` are wrapped in <untrusted_content>…</untrusted_content>, with any
tag of that name inside the value escaped so the data cannot close the block early. Other
double-brace forms such as `{{result:TAM.base}}` are not variables and are left as written.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"
PROMPT_ID_PATTERN = re.compile(r"^[a-z_]+\.v\d+$")
UNTRUSTED_PREFIX = "untrusted_"
UNTRUSTED_OPEN = "<untrusted_content>"
UNTRUSTED_CLOSE = "</untrusted_content>"

_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
# Any opening or closing tag spelling the model might read as our delimiter.
_DELIMITER_TAG = re.compile(r"<(\s*/?\s*untrusted_content\b[^>]*)>", re.IGNORECASE)
_FRONT_MATTER = re.compile(r"\A---\n(?P<meta>.*?)\n---\n(?P<body>.*)\Z", re.DOTALL)
_SECTION = re.compile(r"^##[ \t]+(system|user)[ \t]*$", re.MULTILINE)


class PromptError(ValueError):
    """The prompt id, file or variables are invalid."""


@dataclass(frozen=True)
class Prompt:
    id: str
    description: str
    system: str
    user: str
    sha256: str  # of the file contents; logged instead of prompt text

    @property
    def version(self) -> int:
        return int(self.id.rsplit(".v", 1)[1])


@dataclass(frozen=True)
class RenderedPrompt:
    prompt: Prompt
    system: str
    user: str

    def messages(self) -> list[dict[str, str]]:
        return [
            {"role": "system", "content": self.system},
            {"role": "user", "content": self.user},
        ]


def validate_prompt_id(prompt_id: str) -> str:
    if not isinstance(prompt_id, str) or not PROMPT_ID_PATTERN.fullmatch(prompt_id):
        raise PromptError(f"invalid prompt id {prompt_id!r}")
    return prompt_id


def load_prompt(prompt_id: str, *, prompt_dir: Path | None = None) -> Prompt:
    """Load and validate a prompt file (cached per id and folder)."""
    validate_prompt_id(prompt_id)
    folder = (prompt_dir or PROMPT_DIR).resolve()
    return _load_cached(prompt_id, str(folder))


def clear_cache() -> None:
    _load_cached.cache_clear()


@lru_cache(maxsize=128)
def _load_cached(prompt_id: str, folder: str) -> Prompt:
    base = Path(folder)
    path = (base / f"{prompt_id}.md").resolve()
    if path.parent != base:  # belt and braces: the id pattern already rules out separators
        raise PromptError(f"invalid prompt id {prompt_id!r}")
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PromptError(f"prompt {prompt_id!r} not found") from None
    return _parse(prompt_id, raw)


def _parse(prompt_id: str, raw: str) -> Prompt:
    text = raw.lstrip("﻿").replace("\r\n", "\n")
    match = _FRONT_MATTER.match(text)
    if not match:
        raise PromptError(f"prompt {prompt_id!r}: missing front matter")
    meta: dict[str, str] = {}
    for line in match["meta"].splitlines():
        if not line.strip():
            continue
        key, sep, value = line.partition(":")
        if not sep:
            raise PromptError(f"prompt {prompt_id!r}: bad front matter line")
        meta[key.strip()] = value.strip()
    declared = meta.get("id", "")
    if declared != prompt_id:
        raise PromptError(f"prompt {prompt_id!r}: front matter id {declared!r} differs from file")
    if not PROMPT_ID_PATTERN.fullmatch(declared):
        raise PromptError(f"prompt {prompt_id!r}: id needs a .vN version suffix")

    body = match["body"]
    heads = list(_SECTION.finditer(body))
    names = [h.group(1) for h in heads]
    if names != ["system", "user"]:
        raise PromptError(f"prompt {prompt_id!r}: needs '## system' then '## user' sections")
    if body[: heads[0].start()].strip():
        raise PromptError(f"prompt {prompt_id!r}: text before '## system'")
    system = body[heads[0].end() : heads[1].start()].strip()
    user = body[heads[1].end() :].strip()
    if not system or not user:
        raise PromptError(f"prompt {prompt_id!r}: empty section")
    return Prompt(
        id=declared,
        description=meta.get("description", ""),
        system=system,
        user=user,
        sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )


def escape_untrusted(text: str) -> str:
    """Neutralise delimiter tags inside untrusted text."""
    return _DELIMITER_TAG.sub(lambda m: f"&lt;{m.group(1)}&gt;", text)


def _as_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)


def _render_value(name: str, value: Any) -> str:
    text = _as_text(value)
    if name.startswith(UNTRUSTED_PREFIX):
        return f"{UNTRUSTED_OPEN}\n{escape_untrusted(text)}\n{UNTRUSTED_CLOSE}"
    return text


def render_text(template: str, variables: Mapping[str, Any], *, prompt_id: str = "") -> str:
    """Substitute placeholders in one pass (values are never re-scanned for placeholders)."""
    missing = sorted({m.group(1) for m in _PLACEHOLDER.finditer(template)} - set(variables.keys()))
    if missing:
        raise PromptError(f"prompt {prompt_id!r}: missing variables {missing}")
    return _PLACEHOLDER.sub(lambda m: _render_value(m.group(1), variables[m.group(1)]), template)


def render_prompt(
    prompt_id: str, variables: Mapping[str, Any], *, prompt_dir: Path | None = None
) -> RenderedPrompt:
    prompt = load_prompt(prompt_id, prompt_dir=prompt_dir)
    return RenderedPrompt(
        prompt=prompt,
        system=render_text(prompt.system, variables, prompt_id=prompt_id),
        user=render_text(prompt.user, variables, prompt_id=prompt_id),
    )
