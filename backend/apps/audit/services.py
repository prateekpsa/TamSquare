"""record_event(): the only way audit rows are written."""

from __future__ import annotations

import hashlib
import hmac
from typing import Any

from django.conf import settings
from django.http import HttpRequest
from rest_framework.request import Request

from apps.audit.models import AuditEvent
from core.redaction import scrub_mapping
from core.request_context import get_request_id


def _client_ip(request: Request | HttpRequest) -> str | None:
    meta = request.META
    if settings.TRUST_X_FORWARDED_FOR:
        forwarded = meta.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            # The last entry is the one our trusted proxy appended; earlier entries come from
            # the client and can be forged (same rule as DRF's NUM_PROXIES=1 for throttles).
            return str(forwarded.split(",")[-1].strip())
    addr = meta.get("REMOTE_ADDR")
    return str(addr) if addr else None


def hash_ip(ip: str | None) -> str | None:
    """Salted SHA-256 (HMAC) of the IP; the raw address is never stored."""
    if not ip:
        return None
    return hmac.new(settings.AUDIT_IP_SALT.encode(), ip.encode(), hashlib.sha256).hexdigest()


def record_event(
    action: str,
    object_type: str,
    object_id: str,
    *,
    actor: Any = None,
    request: Request | HttpRequest | None = None,
    data: dict[str, Any] | None = None,
) -> AuditEvent:
    if actor is None and request is not None:
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            actor = user
    return AuditEvent.objects.create(
        action=action[:60],
        object_type=object_type[:60],
        object_id=str(object_id)[:64],
        actor=actor if actor is not None and getattr(actor, "pk", None) else None,
        request_id=get_request_id(),
        ip_hash=hash_ip(_client_ip(request)) if request is not None else None,
        data=scrub_mapping(data or {}),
    )
