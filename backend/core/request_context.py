"""Per-request context (request ID) shared by logging, errors and audit events."""

from __future__ import annotations

import uuid
from contextvars import ContextVar

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def get_request_id() -> str | None:
    return _request_id.get()


def set_request_id(value: str | None) -> None:
    _request_id.set(value)


def parse_request_id(raw: str | None) -> str:
    """Accept a client-sent X-Request-ID only if it is a UUID; otherwise make a new one."""
    if raw:
        try:
            return str(uuid.UUID(raw.strip()))
        except ValueError:
            pass
    return str(uuid.uuid4())
