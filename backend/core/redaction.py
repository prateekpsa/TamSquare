"""Strip secrets from URLs, headers, params and text before they are logged or stored.

security.md §5: key parameters are removed from URLs and headers before snapshots are
saved or anything is logged. Some APIs (BEA) also echo the key inside the response body,
so known secret values are scrubbed from bodies too.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping
from functools import lru_cache
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

REDACTED = "[REDACTED]"

# Query parameter and header names that carry credentials (compared case-insensitively).
SECRET_PARAM_NAMES: frozenset[str] = frozenset(
    {
        "key",
        "api_key",
        "apikey",
        "api-key",
        "userid",
        "registrationkey",
        "subscription-key",
        "subscription_key",
        "ocp-apim-subscription-key",
        "app_key",
        "app_id",
        "token",
        "access_token",
        "authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "password",
        "secret",
        "client_secret",
    }
)

# Environment variables whose values must never appear in logs or stored responses.
_SECRET_ENV_PATTERN = re.compile(r"(KEY|SECRET|PASSWORD|TOKEN|USER_ID|APP_ID)$")
_MIN_SECRET_LENGTH = 8


# Substrings that mark a name as secret: covers *_secret, *-api-key (X-Goog-Api-Key), private_key.
_SECRET_NAME_PARTS = (
    "password",
    "secret",
    "token",
    "api_key",
    "apikey",
    "api-key",
    "private_key",
    "private-key",
    "privatekey",
    "credential",
)


def is_secret_name(name: str) -> bool:
    lowered = name.lower()
    return lowered in SECRET_PARAM_NAMES or any(part in lowered for part in _SECRET_NAME_PARTS)


# name=value pairs inside free text (URLs in log fields, messages): `?api_key=...&x=1`.
_QUERY_PAIR = re.compile(r"(?P<lead>[?&;]|\b)(?P<name>[A-Za-z0-9_.\-]+)=(?P<value>[^&#\s\"'<>]+)")


def redact_query_pairs(text: str) -> str:
    """Replace the value of every `name=value` pair whose name looks secret, in any text."""

    def replace(match: re.Match[str]) -> str:
        if not is_secret_name(match["name"]):
            return match.group(0)
        return f"{match['lead']}{match['name']}={REDACTED}"

    return _QUERY_PAIR.sub(replace, text)


@lru_cache(maxsize=1)
def _env_secret_values() -> tuple[str, ...]:
    values = {
        value
        for name, value in os.environ.items()
        if _SECRET_ENV_PATTERN.search(name) and value and len(value) >= _MIN_SECRET_LENGTH
    }
    # Longest first so a secret that contains another is replaced whole.
    return tuple(sorted(values, key=len, reverse=True))


def reset_secret_cache() -> None:
    """For tests that change the environment."""
    _env_secret_values.cache_clear()


def known_secret_values(extra: Iterable[str] = ()) -> tuple[str, ...]:
    values = set(_env_secret_values())
    values.update(v for v in extra if v and len(v) >= _MIN_SECRET_LENGTH)
    return tuple(sorted(values, key=len, reverse=True))


def redact_text(text: str, extra_secrets: Iterable[str] = ()) -> str:
    for secret in known_secret_values(extra_secrets):
        text = text.replace(secret, REDACTED)
    return text


def redact_bytes(data: bytes, extra_secrets: Iterable[str] = ()) -> bytes:
    for secret in known_secret_values(extra_secrets):
        data = data.replace(secret.encode(), REDACTED.encode())
    return data


def redact_params(params: Mapping[str, Any] | Iterable[tuple[str, Any]]) -> dict[str, Any]:
    items = params.items() if isinstance(params, Mapping) else params
    result: dict[str, Any] = {}
    for name, value in items:
        result[str(name)] = REDACTED if is_secret_name(str(name)) else value
    return result


def redact_headers(headers: Mapping[str, str]) -> dict[str, str]:
    return {k: (REDACTED if is_secret_name(k) else v) for k, v in headers.items()}


def redact_url(url: str) -> str:
    """Remove credential query parameters and any user:password part from a URL."""
    parts = urlsplit(url)
    netloc = parts.netloc.rsplit("@", 1)[-1]
    query = urlencode(
        [
            (k, REDACTED if is_secret_name(k) else v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
        ],
        safe="[]",
    )
    return redact_text(urlunsplit((parts.scheme, netloc, parts.path, query, parts.fragment)))


def scrub_mapping(data: Any) -> Any:
    """Recursively replace values under secret-looking keys (for logs and audit data)."""
    if isinstance(data, Mapping):
        return {
            k: (REDACTED if is_secret_name(str(k)) else scrub_mapping(v)) for k, v in data.items()
        }
    if isinstance(data, list | tuple):
        return [scrub_mapping(v) for v in data]
    if isinstance(data, str):
        return redact_query_pairs(redact_text(data))
    if isinstance(data, bytes | bytearray):
        return redact_bytes(bytes(data))
    if isinstance(data, BaseException):
        # Rendered as text here, so a key in the message cannot reach the log through repr().
        return redact_query_pairs(redact_text(f"{type(data).__name__}: {data}"))
    return data
