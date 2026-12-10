"""Local development on a developer machine (Docker services + native Ollama)."""

from .base import *  # noqa: F403
from .base import env

DEBUG = env.bool("DJANGO_DEBUG", default=True)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

# Vite dev server proxies /api to Django, so the web app stays same-origin.
CSRF_TRUSTED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]

# Celery on Windows needs --pool=solo; run tasks inline only when asked.
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)

# The dev servers run over plain http on 127.0.0.1; not every browser accepts Secure
# cookies there. Every other environment keeps Secure cookies (base.py default).
AUTH_COOKIE_SECURE = env.bool("AUTH_COOKIE_SECURE", default=False)

# Readable console logs locally; JSON everywhere else.
configure_logging(  # noqa: F405
    json_logs=env.bool("LOG_JSON", default=False), level=env("LOG_LEVEL", default="INFO")
)
