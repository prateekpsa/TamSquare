"""Test settings.

Locally, values come from backend/.env (same Docker Postgres; pytest-django
creates a separate test_<name> database). In CI there is no .env, so the
defaults below match the CI service containers.
"""

import os
from pathlib import Path

import environ

_env_file = Path(__file__).resolve().parents[2] / ".env"
if _env_file.exists():
    environ.Env.read_env(_env_file)

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-a-secret")
os.environ.setdefault("DATABASE_URL", "postgres://tamsquare:tamsquare@127.0.0.1:5433/tamsquare")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/15")

from .base import *  # noqa: E402, F403

DEBUG = False
# Parallel test runs (several agents/terminals) each need their own test database.
DATABASES["default"].setdefault("TEST", {})["NAME"] = os.environ.get(  # noqa: F405
    "TEST_DB_NAME", "test_tamsquare"
)
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CELERY_TASK_ALWAYS_EAGER = True
CELERY_BROKER_URL = "memory://"
# Connector tests replay recorded responses; the limiter has its own tests against Redis.
OUTBOUND_RATE_LIMITS_ENABLED = False
# Fixed local storage root for tests (each test overrides it with tmp_path where it writes).
STORAGE_LOCAL_ROOT = Path(__file__).resolve().parents[2] / "var" / "test-storage"
configure_logging(json_logs=False, level="WARNING")  # noqa: F405
