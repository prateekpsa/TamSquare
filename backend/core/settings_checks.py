"""Start-up checks for staging and production settings (security.md §4, §13).

`config/settings/production.py` calls `check_production_settings(globals())`; a bad value stops
the process before it serves a request. Kept free of Django imports so it runs at settings time.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

MIN_KEY_LENGTH = 50


class InsecureSettings(Exception):
    """Raised at start-up when production settings break a security rule."""


def _is_https_origin(origin: str) -> bool:
    parts = urlsplit(origin)
    return parts.scheme == "https" and bool(parts.hostname) and parts.path in ("", "/")


def problems(cfg: Mapping[str, Any]) -> list[str]:
    """Every rule the settings break; an empty list means the settings are acceptable."""
    found: list[str] = []
    secret = str(cfg.get("SECRET_KEY") or "")
    jwt_key = str((cfg.get("SIMPLE_JWT") or {}).get("SIGNING_KEY") or "")
    if len(secret) < MIN_KEY_LENGTH or secret.startswith("django-insecure"):
        found.append(f"DJANGO_SECRET_KEY must be a random value of at least {MIN_KEY_LENGTH} chars")
    if len(jwt_key) < MIN_KEY_LENGTH:
        found.append(f"JWT_SIGNING_KEY must be a random value of at least {MIN_KEY_LENGTH} chars")
    if jwt_key and jwt_key == secret:
        found.append("JWT_SIGNING_KEY must differ from DJANGO_SECRET_KEY")
    if cfg.get("DEBUG"):
        found.append("DEBUG must be False")
    hosts = list(cfg.get("ALLOWED_HOSTS") or [])
    if not hosts or any(h == "*" or h.startswith("*") for h in hosts):
        found.append("DJANGO_ALLOWED_HOSTS must list exact host names")
    csrf_origins = list(cfg.get("CSRF_TRUSTED_ORIGINS") or [])
    if not csrf_origins or not all(_is_https_origin(o) for o in csrf_origins):
        found.append("CSRF_TRUSTED_ORIGINS must list exact https origins")
    if cfg.get("CORS_ALLOW_ALL_ORIGINS") or cfg.get("CORS_ALLOW_CREDENTIALS"):
        found.append("CORS must not allow all origins or credentials")
    if not all(_is_https_origin(o) for o in cfg.get("CORS_ALLOWED_ORIGINS") or []):
        found.append("CORS_ALLOWED_ORIGINS must list exact https origins only")
    if cfg.get("CORS_ALLOWED_ORIGIN_REGEXES"):
        found.append("CORS_ALLOWED_ORIGIN_REGEXES must not be used")
    for name in (
        "SECURE_SSL_REDIRECT",
        "SESSION_COOKIE_SECURE",
        "CSRF_COOKIE_SECURE",
        "AUTH_COOKIE_SECURE",
    ):
        if cfg.get(name) is not True:
            found.append(f"{name} must be True")
    if int(cfg.get("SECURE_HSTS_SECONDS") or 0) < 31_536_000:
        found.append("SECURE_HSTS_SECONDS must be at least one year")
    admin_path = str(cfg.get("ADMIN_PATH") or "").strip("/")
    if admin_path in ("", "admin"):
        found.append("DJANGO_ADMIN_PATH must not be the default 'admin/'")
    return found


def check_production_settings(cfg: Mapping[str, Any]) -> None:
    found = problems(cfg)
    if found:
        raise InsecureSettings("Insecure production settings: " + "; ".join(found))
