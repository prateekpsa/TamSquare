"""Production. Values come from the secret store as environment variables
(security.md §5, §13)."""

from core.settings_checks import check_production_settings

from .base import *  # noqa: F403
from .base import SIMPLE_JWT, env

DEBUG = False
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS")

# Separate JWT key, required (no fallback to SECRET_KEY): rotating one must not affect the other.
SIMPLE_JWT = {**SIMPLE_JWT, "SIGNING_KEY": env("JWT_SIGNING_KEY")}
AUTH_COOKIE_SECURE = True

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31_536_000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
if env.bool("DJANGO_BEHIND_TRUSTED_PROXY", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Every alias: default, and owner when DATABASE_OWNER_URL is set.
for _db in DATABASES.values():  # noqa: F405
    _db.setdefault("OPTIONS", {})["sslmode"] = "require"

check_production_settings(globals())
