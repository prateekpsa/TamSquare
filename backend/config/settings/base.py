"""Settings shared by every environment."""

import hashlib
from datetime import timedelta
from pathlib import Path

import environ

from core.logging import configure_logging

BASE_DIR = Path(__file__).resolve().parents[2]  # backend/

env = environ.Env()
env_file = BASE_DIR / ".env"
if env_file.exists():
    environ.Env.read_env(env_file)

# --- Core -----------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS: list[str] = env.list("DJANGO_ALLOWED_HOSTS", default=[])
ADMIN_PATH = env("DJANGO_ADMIN_PATH", default="tam-admin/")

INSTALLED_APPS = [
    "core.admin_apps.TamAdminConfig",  # django.contrib.admin with the admin-role site
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    # Third party
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "drf_spectacular",
    # TamSquare
    "apps.accounts",
    "apps.audit",
    "apps.taxonomy",
    "apps.sources",
    "apps.ledger",
    "apps.estimates",
    "apps.exports",
    "apps.evidence",
    "apps.agent",
]

AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    "core.middleware.RequestIDMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.SecurityHeadersMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Last, so its 413 passes back through every middleware above and gets the security
    # headers. It still runs before any view or parser reads the body.
    "core.middleware.BodySizeLimitMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# --- Database (PostgreSQL 16 + pgvector; Docker locally) -------------------
# DATABASE_URL is the runtime connection. With a separate least-privilege role
# (infra/postgres/app_role.sql) it connects as that role, and DATABASE_OWNER_URL (the table
# owner) adds the "owner" alias, used only for `migrate --database owner`, `setup_db_roles` and
# `prune_audit_events`. Without DATABASE_OWNER_URL everything uses DATABASE_URL, as before.
# Give DATABASE_OWNER_URL only to the processes that need it, never to the web app in production.
DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DATABASE_CONN_MAX_AGE", default=60)
if env("DATABASE_OWNER_URL", default=""):
    DATABASES["owner"] = env.db("DATABASE_OWNER_URL")
# Name of the application role; audit migration 0003 and setup_db_roles use it.
DATABASE_APP_ROLE = env("POSTGRES_APP_USER", default="tamsquare_app")
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Redis: cache, Celery broker ------------------------------------------
REDIS_URL = env("REDIS_URL")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = None  # results live in PostgreSQL, not Celery
CELERY_TASK_DEFAULT_QUEUE = "agent"
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TIMEZONE = "UTC"

# --- Internationalisation ---------------------------------------------------
LANGUAGE_CODE = "en-gb"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# --- Static files -----------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# --- Security baseline (security.md §8, §9, §13) ----------------------------
DATA_UPLOAD_MAX_MEMORY_SIZE = 64 * 1024  # 64 KB request bodies
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
X_FRAME_OPTIONS = "DENY"
CSRF_COOKIE_HTTPONLY = False  # the SPA reads it to send X-CSRFToken
SESSION_COOKIE_HTTPONLY = True
CORS_ALLOWED_ORIGINS: list[str] = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_ALLOW_CREDENTIALS = False  # add-in uses bearer tokens only (security.md §4.4)

CSRF_FAILURE_VIEW = "core.exceptions.csrf_failure"
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)
PERMISSIONS_POLICY = (
    "accelerometer=(), camera=(), geolocation=(), gyroscope=(), magnetometer=(), "
    "microphone=(), payment=(), usb=()"
)
# Only behind a trusted reverse proxy that sets X-Forwarded-For itself.
TRUST_X_FORWARDED_FOR = env.bool("TRUST_X_FORWARDED_FOR", default=False)
# Salt for audit IP hashes, derived from SECRET_KEY so no extra secret is needed.
AUDIT_IP_SALT = hashlib.sha256(f"audit-ip:{SECRET_KEY}".encode()).hexdigest()

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
        "OPTIONS": {"user_attributes": ("email", "display_name")},  # our User has no first_name
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Authentication: local sign-in + JWT cookies (security.md §4.1, ADR AD-13) --
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=10),
    "REFRESH_TOKEN_LIFETIME": timedelta(hours=8),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": False,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": env("JWT_SIGNING_KEY", default=SECRET_KEY),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
    "AUTH_HEADER_TYPES": ("Bearer",),
}
AUTH_COOKIE_SECURE = env.bool("AUTH_COOKIE_SECURE", default=True)

# --- Django REST Framework: no default-allow (security.md §3) --------------
REST_FRAMEWORK = {
    # Bearer first, so a request carrying both a bearer token and the cookie is rejected.
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.accounts.auth.bearer.AddinBearerAuthentication",
        "apps.accounts.auth.authentication.CookieJWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["core.parsers.LimitedJSONParser"],
    "DEFAULT_PAGINATION_CLASS": "core.pagination.EnvelopeCursorPagination",
    "EXCEPTION_HANDLER": "core.exceptions.api_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": ["core.throttles.DefaultUserThrottle"],
    # api_contracts.md §10; adjustable without code changes.
    "DEFAULT_THROTTLE_RATES": {
        "user": env("THROTTLE_USER", default="1200/hour"),
        "auth": env("THROTTLE_AUTH", default="30/minute"),
        "estimate_create": env("THROTTLE_ESTIMATE_CREATE", default="30/hour"),
        "estimate_edit": env("THROTTLE_ESTIMATE_EDIT", default="300/hour"),
        "published_figure": env("THROTTLE_PUBLISHED_FIGURE", default="60/hour"),
        "export": env("THROTTLE_EXPORT", default="20/hour"),
        "admin_login": env("THROTTLE_ADMIN_LOGIN", default="10/minute"),
    },
    "UNAUTHENTICATED_USER": "django.contrib.auth.models.AnonymousUser",
    # Client IP for throttles: without this DRF trusts any X-Forwarded-For header, so a caller
    # could rotate it to escape the per-IP auth limit. 0 = use REMOTE_ADDR only; behind one
    # trusted proxy, the address that proxy appended (security.md §11).
    "NUM_PROXIES": env.int("DRF_NUM_PROXIES", default=1 if TRUST_X_FORWARDED_FOR else 0),
}

# Estimates in progress per user (security.md §11); creating another returns 429.
MAX_ACTIVE_ESTIMATES_PER_USER = env.int("MAX_ACTIVE_ESTIMATES_PER_USER", default=3)
# Retries of one failed estimate (POST /estimates/{id}/retry); the next one returns 409.
MAX_ESTIMATE_RETRIES = env.int("MAX_ESTIMATE_RETRIES", default=3)

SPECTACULAR_SETTINGS = {
    "TITLE": "TamSquare API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

# --- Outbound calls to data sources (core/http.py) --------------------------
# Generic agent for all sources. SEC requires a contact address, so SEC_USER_AGENT is sent to
# SEC only and is not shared with other hosts.
OUTBOUND_USER_AGENT = env("OUTBOUND_USER_AGENT", default="TamSquare/0.1")
SEC_USER_AGENT = env("SEC_USER_AGENT", default="")
OUTBOUND_RATE_LIMITS_ENABLED = env.bool("OUTBOUND_RATE_LIMITS_ENABLED", default=True)
# Official-API responses (2xx only) are cached by the request with credentials removed, so
# repeat runs do not spend rate-limited calls (OECD ~60 downloads an hour). 0 disables.
SOURCE_RESPONSE_CACHE_TTL_SECONDS = env.int(
    "SOURCE_RESPONSE_CACHE_TTL_SECONDS", default=7 * 24 * 3600
)
# True: skip cache reads so connectors fetch fresh data (the new responses refresh the cache).
SOURCE_RESPONSE_CACHE_BYPASS = env.bool("SOURCE_RESPONSE_CACHE_BYPASS", default=False)
DATA_SOURCES_SEED = BASE_DIR / "data" / "sources" / "data_sources.json"
TAXONOMY_DATA_DIR = BASE_DIR / "data" / "taxonomy"

# --- Logging (structlog, JSON; security.md §10) ----------------------------
LOGGING_CONFIG = None
configure_logging(
    json_logs=env.bool("LOG_JSON", default=True), level=env("LOG_LEVEL", default="INFO")
)

# --- Local AI services ------------------------------------------------------
OLLAMA_BASE_URL = env("OLLAMA_BASE_URL", default="http://localhost:11434")
OLLAMA_CHAT_MODEL = env("OLLAMA_CHAT_MODEL", default="llama3.1:8b")
OLLAMA_EMBED_MODEL = env("OLLAMA_EMBED_MODEL", default="nomic-embed-text")

# LLM gateway (apps/agent/llm/gateway.py). Confidential estimates always use local Ollama.
# Hosted models ("provider/model") are tried in order for public/internal work, only when their
# key is set; Gemini's free tier is limited to public work (security.md §7.1).
LLM_GATEWAY_CLASS = "apps.agent.llm.gateway.LiteLLMGateway"
LLM_HOSTED_MODELS: list[str] = env.list("LLM_HOSTED_MODELS", default=[])
LLM_TIMEOUT_SECONDS = env.int("LLM_TIMEOUT_SECONDS", default=300)
LLM_SEED = env.int("LLM_SEED", default=0)
# Reply cache: the same request (model route, prompt + rendered variables, schema) gets the same
# stored reply, so re-running a question gives the same answer unless an input changed.
# Confidential estimates are never cached. False disables it (the --fresh option of
# run_estimate/run_evaluation does that for one run).
LLM_CACHE_ENABLED = env.bool("LLM_CACHE_ENABLED", default=True)
LLM_CACHE_TTL_SECONDS = env.int("LLM_CACHE_TTL_SECONDS", default=7 * 24 * 3600)

# OpenAI: when OPENAI_API_KEY is set it serves every confidentiality level first (Ollama stays
# the fallback). Only models in OPENAI_ALLOWED_MODELS are
# ever called, so a typo or a changed .env cannot switch to a pricier model.
OPENAI_API_KEY = env("OPENAI_API_KEY", default="")
OPENAI_ALLOWED_MODELS: tuple[str, ...] = ("gpt-5.4-nano",)
OPENAI_MODEL = env("OPENAI_MODEL", default="gpt-5.4-nano")
# "none" = no hidden reasoning tokens: cheapest and fastest; enough for JSON extraction.
OPENAI_REASONING_EFFORT = env("OPENAI_REASONING_EFFORT", default="none")
OPENAI_TIMEOUT_SECONDS = env.int("OPENAI_TIMEOUT_SECONDS", default=120)
# USD per million tokens, used only to log the cost of each call.
OPENAI_MODEL_INPUT_PER_MTOK = env.float("OPENAI_MODEL_INPUT_PER_MTOK", default=0.20)
OPENAI_MODEL_OUTPUT_PER_MTOK = env.float("OPENAI_MODEL_OUTPUT_PER_MTOK", default=1.25)
OPENAI_MODEL_CACHED_INPUT_PER_MTOK = env.float("OPENAI_MODEL_CACHED_INPUT_PER_MTOK", default=0.02)

# Web evidence pipeline (apps/evidence). Tavily is used only when its key is set and never for
# confidential estimates.
TAVILY_API_KEY = env("TAVILY_API_KEY", default="")
# Free plan: 1,000 credits a month (1 per basic search). Calls stop at this many per calendar
# month (counted in the cache, so across workers), leaving a margin for manual use.
TAVILY_MONTHLY_CREDIT_LIMIT = env.int("TAVILY_MONTHLY_CREDIT_LIMIT", default=900)
# Web search results are cached (Redis) by provider, normalised query and parameters, so repeat
# runs (accuracy benchmarks) see the same results and spend no Tavily credit. 0 disables.
SEARCH_CACHE_TTL_SECONDS = env.int("SEARCH_CACHE_TTL_SECONDS", default=30 * 24 * 3600)
# True: skip cache reads (fresh results; they refresh the cache). For operators.
SEARCH_CACHE_BYPASS = env.bool("SEARCH_CACHE_BYPASS", default=False)
# Master switch for the evidence caches (search results above and fetched pages): pages are
# kept for EVIDENCE_CACHE_TTL_SECONDS so a re-run reads the same page text. Confidential
# estimates are never cached. False disables them (the --fresh option does that for one run).
EVIDENCE_CACHE_ENABLED = env.bool("EVIDENCE_CACHE_ENABLED", default=True)
EVIDENCE_CACHE_TTL_SECONDS = env.int("EVIDENCE_CACHE_TTL_SECONDS", default=7 * 24 * 3600)
EVIDENCE_MAX_PAGE_BYTES = env.int("EVIDENCE_MAX_PAGE_BYTES", default=5 * 1024 * 1024)
EVIDENCE_FETCH_TIMEOUT_SECONDS = env.int("EVIDENCE_FETCH_TIMEOUT_SECONDS", default=10)
EVIDENCE_RESPECT_ROBOTS = env.bool("EVIDENCE_RESPECT_ROBOTS", default=True)
EVIDENCE_DOMAIN_INTERVAL_SECONDS = env.int("EVIDENCE_DOMAIN_INTERVAL_SECONDS", default=2)
SEARXNG_BASE_URL = env("SEARXNG_BASE_URL", default="http://127.0.0.1:8888")
# SearXNG waits on several upstream engines; 10 s times out often, and a timeout would
# otherwise spend a Tavily credit.
SEARXNG_TIMEOUT_SECONDS = env.float("SEARXNG_TIMEOUT_SECONDS", default=20.0)

# --- Storage ----------------------------------------------------------------
STORAGE_BACKEND = env("STORAGE_BACKEND", default="local")
STORAGE_LOCAL_ROOT = BASE_DIR / env("STORAGE_LOCAL_ROOT", default="var/storage")

# --- Excel add-in: bearer tokens + CORS (security.md §4.3, §4.4; ADR AD-14) ----
# Exact HTTPS origins of the add-in. They are added to CORS_ALLOWED_ORIGINS for /api/v1/ only,
# without credentials (bearer tokens, no cookies). The web app is same-origin and needs no CORS.
ADDIN_ALLOWED_ORIGINS: list[str] = env.list("ADDIN_ALLOWED_ORIGINS", default=[])
CORS_ALLOWED_ORIGINS = [*CORS_ALLOWED_ORIGINS, *ADDIN_ALLOWED_ORIGINS]
CORS_URLS_REGEX = r"^/api/v1/.*$"
CORS_ALLOW_METHODS = ("GET", "POST", "PATCH", "PUT")
CORS_ALLOW_HEADERS = ("authorization", "content-type", "idempotency-key")
# Response headers the add-in may read: the request ID (shown in errors) and Retry-After (429).
CORS_EXPOSE_HEADERS = ("X-Request-ID", "Retry-After")
CORS_ALLOW_CREDENTIALS = False
