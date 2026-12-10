"""Production hardening and password rules (security.md §4.1, §13)."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from apps.accounts.models import User
from core.settings_checks import problems

BACKEND = Path(__file__).resolve().parents[2]

_PROBE = (
    "import json; from django.conf import settings as s; "
    "print(json.dumps({'debug': s.DEBUG, 'ssl': s.SECURE_SSL_REDIRECT, "
    "'auth_secure': s.AUTH_COOKIE_SECURE, 'hsts': s.SECURE_HSTS_SECONDS, "
    "'jwt_is_separate': s.SIMPLE_JWT['SIGNING_KEY'] != s.SECRET_KEY, "
    "'num_proxies': s.REST_FRAMEWORK['NUM_PROXIES']}))"
)


def _production_env(**overrides: str) -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "DJANGO_SETTINGS_MODULE": "config.settings.production",
            "DJANGO_SECRET_KEY": secrets.token_urlsafe(48),
            "JWT_SIGNING_KEY": secrets.token_urlsafe(48),
            "DJANGO_ALLOWED_HOSTS": "tam.example.org",
            "CSRF_TRUSTED_ORIGINS": "https://tam.example.org",
            "CORS_ALLOWED_ORIGINS": "https://addin.example.org",
            "DJANGO_ADMIN_PATH": "ops-console/",
            "DATABASE_URL": "postgres://app:unused@127.0.0.1:5432/tamsquare",
            "REDIS_URL": "redis://127.0.0.1:6379/0",
        }
    )
    env.update(overrides)
    return env


def _load_production(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed interpreter and arguments
        [sys.executable, "-c", _PROBE],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_production_settings_load_hardened() -> None:
    result = _load_production(_production_env())
    assert result.returncode == 0, result.stderr[-2000:]
    loaded = json.loads(result.stdout.strip().splitlines()[-1])
    assert loaded["debug"] is False
    assert loaded["ssl"] is True and loaded["auth_secure"] is True
    assert loaded["hsts"] == 31_536_000
    assert loaded["jwt_is_separate"] is True
    assert isinstance(loaded["num_proxies"], int)


def test_production_requires_a_separate_jwt_key() -> None:
    env = _production_env()
    same = _load_production({**env, "JWT_SIGNING_KEY": env["DJANGO_SECRET_KEY"]})
    assert same.returncode != 0
    assert "JWT_SIGNING_KEY must differ" in same.stderr
    missing = _load_production({**env, "JWT_SIGNING_KEY": ""})
    assert missing.returncode != 0
    assert "JWT_SIGNING_KEY must be a random value" in missing.stderr


def _good_config() -> dict[str, Any]:
    return {
        "SECRET_KEY": "s" * 60,
        "SIMPLE_JWT": {"SIGNING_KEY": "j" * 60},
        "DEBUG": False,
        "ALLOWED_HOSTS": ["tam.example.org"],
        "CSRF_TRUSTED_ORIGINS": ["https://tam.example.org"],
        "CORS_ALLOWED_ORIGINS": ["https://addin.example.org"],
        "CORS_ALLOW_CREDENTIALS": False,
        "SECURE_SSL_REDIRECT": True,
        "SESSION_COOKIE_SECURE": True,
        "CSRF_COOKIE_SECURE": True,
        "AUTH_COOKIE_SECURE": True,
        "SECURE_HSTS_SECONDS": 31_536_000,
        "ADMIN_PATH": "tam-admin/",
    }


def test_settings_checker_accepts_hardened_config() -> None:
    assert problems(_good_config()) == []


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"DEBUG": True}, "DEBUG"),
        ({"ALLOWED_HOSTS": ["*"]}, "DJANGO_ALLOWED_HOSTS"),
        ({"CSRF_TRUSTED_ORIGINS": ["http://tam.example.org"]}, "CSRF_TRUSTED_ORIGINS"),
        ({"CORS_ALLOWED_ORIGINS": ["*"]}, "CORS_ALLOWED_ORIGINS"),
        ({"CORS_ALLOW_ALL_ORIGINS": True}, "CORS must not"),
        ({"CORS_ALLOW_CREDENTIALS": True}, "CORS must not"),
        ({"AUTH_COOKIE_SECURE": False}, "AUTH_COOKIE_SECURE"),
        ({"SECURE_HSTS_SECONDS": 3600}, "SECURE_HSTS_SECONDS"),
        ({"ADMIN_PATH": "admin/"}, "DJANGO_ADMIN_PATH"),
        ({"SECRET_KEY": "django-insecure-" + "x" * 50}, "DJANGO_SECRET_KEY"),
    ],
)
def test_settings_checker_rejects(change: dict[str, Any], message: str) -> None:
    found = problems({**_good_config(), **change})
    assert any(message in p for p in found), found


def test_throttles_do_not_trust_client_forwarded_for_by_default() -> None:
    assert settings.REST_FRAMEWORK["NUM_PROXIES"] is not None


@pytest.mark.django_db
def test_password_similar_to_display_name_is_rejected() -> None:
    user = User(email="b.quist@example.org", display_name="Bartholomew Quist")
    with pytest.raises(ValidationError) as excinfo:
        validate_password("Bartholomew Quist1", user)
    assert "password_too_similar" in {e.code for e in excinfo.value.error_list}
    validate_password("plum-orbit-canvas-77", user)  # unrelated passphrase is fine
