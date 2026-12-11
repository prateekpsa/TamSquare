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

# With OpenAI (gpt-5.4-nano) use the full limits: 12k characters per page (~3k tokens, about
# $0.0006 per page) and three pages per evidence type.
# Without it, llama3.1:8b on a laptop CPU takes ~10 min for a 12k-character page, so keep local
# runs practical: the most relevant ~3k characters of each page, one page per evidence type.
_USING_OPENAI = bool(OPENAI_API_KEY)  # noqa: F405
EVIDENCE_LLM_MAX_CHARS = env.int(
    "EVIDENCE_LLM_MAX_CHARS", default=12_000 if _USING_OPENAI else 3000
)
AGENT_EVIDENCE_PAGES_PER_CATEGORY = env.int(
    "AGENT_EVIDENCE_PAGES_PER_CATEGORY", default=3 if _USING_OPENAI else 1
)
# Structured replies on CPU can exceed base.py's 300 s; give each call 15 minutes locally.
LLM_TIMEOUT_SECONDS = env.int("LLM_TIMEOUT_SECONDS", default=900)
OLLAMA_NUM_CTX = env.int("OLLAMA_NUM_CTX", default=8192)

# Excel add-in dev server (Office add-ins need HTTPS); see base.py.
ADDIN_ALLOWED_ORIGINS = env.list("ADDIN_ALLOWED_ORIGINS", default=["https://localhost:3000"])
CORS_ALLOWED_ORIGINS = list(dict.fromkeys([*CORS_ALLOWED_ORIGINS, *ADDIN_ALLOWED_ORIGINS]))  # noqa: F405
