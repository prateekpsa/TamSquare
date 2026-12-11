# Security review — Phase 5 testing checklist

**Date:** 10 Dec 2026
**Scope:** `docs/security.md` §15 checklist, run against the backend (Django), the frontend and the Excel add-in on the local development machine (Windows 11). There is no staging environment yet.
**Audience:** project owner and company security contact.

Test runs used a separate test database (`TEST_DB_NAME=test_tam_sec`). Each suite was run once.

## 1. Checklist results

| # | §15 item | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Permission matrix passes for every endpoint × role × ownership | **Pass** | `tests/test_permissions_matrix.py`: 199 passed, 1 skipped (owner × `/schema/` is the same case as other_analyst). |
| 2 | SSRF test suite passes | **Pass** | `apps/evidence/tests/test_fetcher_ssrf.py`: 60 passed. |
| 3 | Prompt-injection fixtures produce no tool calls and no unquoted numbers | **Pass** | `apps/evidence/tests/test_injection.py`: 8 passed. Pages with hidden instructions reach the model only inside `untrusted_*` variables. Injected values (`999`, `USD 999 billion`, fake closing tag) create no facts, and the real quoted figure on the same page survives. "No tool calls" holds by design rather than by test: `LiteLLMGateway.structured()` is the only model entry point, it returns a fixed Pydantic schema, and `litellm.completion` is never given `tools` or `tool_choice` (`apps/agent/llm/gateway.py`, the only module that imports LiteLLM). |
| 4 | Citation validator rejects narratives with unbound numbers | **Pass** | `apps/agent/tests/test_citation_validator.py`: 2 passed. Stray `12` and `24` are reported, as are unknown or unused placeholders. Plain years (`2023`, `2025`) are allowed by design. |
| 5 | No secrets in logs (log capture with real-looking keys) | **Pass, with recorded exceptions** | New `core/tests/test_log_redaction.py`: 7 passed, 4 expected failures (strict xfail, see F2). It uses the app's own `configure_logging` with the JSON renderer. Keys are placed in URLs, params, headers, cookies, nested dicts, positional args, exception messages, chained tracebacks and stdlib (foreign) records, plus 13 env-var secrets set with monkeypatch. It also covers the `core/http.py` outbound log (retry, redirect with keys in `Location`, transport error), the access log (path only, no query string), and the `httpx`/`httpcore` loggers, which stay at WARNING even when `LOG_LEVEL=DEBUG`. Nothing leaked from current call sites. |
| 6 | Security headers present | **Pass in-process; staging check not run** | New `tests/test_security_headers.py`: 14 passed, 1 expected failure (F1). Endpoint types checked: JSON API, JSON list, SSE, signed file download, `/health/live`, 404, 401, CSRF 403, admin HTML. Headers checked: CSP with `frame-ancestors 'none'`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`, `X-Frame-Options: DENY` and COOP. Login and refresh cookies are `HttpOnly`, SameSite Lax (access) and Strict (refresh), with the right `Path` and max-age, and `Secure` follows `AUTH_COOKIE_SECURE`. HSTS and the HTTPS redirect work when enabled. Production and staging settings, imported in a subprocess with dummy env vars, enable SSL redirect, one-year HSTS with subdomains, secure cookies, `sslmode=require`, and do not set CORS credentials. |
| 7 | Dependency and secret scans clean, or exceptions recorded | **Pass, with recorded exceptions** | pip-audit 2.10.1: no known vulnerabilities. `npm audit --omit=dev`: 0 in `frontend/` and 0 in `addin/` (a full audit including dev dependencies also found 0 in both). Bandit 1.9.4: 0 issues in 17,344 lines (it excludes `tests` and `.venv`). gitleaks v8.30.1 (`--no-git --redact`; excludes `.venv`, `node_modules`, caches and `backend/.env`): 4 findings, all non-secrets (F3). `.env` value check: 0 matches (section 2). |
| 8 | Confidential estimate reaches only the local model or the pinned OpenAI model (policy `security.md` §7.1, decided 11 Dec 2026) | **Pass** | `apps/agent/tests/test_gateway.py`: 11 passed. With hosted models and keys configured, a public call goes to the hosted model, but a confidential call goes only to `ollama_chat/<model>` at `OLLAMA_BASE_URL`, plus the pinned OpenAI model first when `OPENAI_API_KEY` is set. When Ollama fails, the call raises `LLMError` instead of falling back to a hosted model. Callers pass `estimate.confidentiality` (`apps/agent/nodes/common.py`, `apps/evidence/pipeline.py`), and an unknown level is refused. |

## 2. `.env` values in stored files

Each of the 11 secret-named `backend/.env` variables (names ending in KEY, SECRET, PASSWORD, TOKEN, USER_ID or APP_ID, with values of at least 8 characters) was compared, raw and URL-encoded, against 72 files: 19 VCR cassettes, 4 test fixture pages, 48 files under `backend/var` (stored snapshots), and the shared test fixtures and factories. The comparison found **0 matches**. The repository contains no `*.log` files. Values were compared in memory and never printed.

## 3. Findings

| ID | Severity | Finding | Recommended action |
| --- | --- | --- | --- |
| F1 | Low | The 413 "payload too large" response carries **none** of the security headers. `BodySizeLimitMiddleware` returns early, before `SecurityMiddleware`, `SecurityHeadersMiddleware` and `XFrameOptionsMiddleware` run (`backend/core/middleware.py`, order set in `config/settings/base.py` `MIDDLEWARE`). The body is a fixed JSON error with no user content, so the practical risk is low. | Put the security-header middleware outside `BodySizeLimitMiddleware`, or have the 413 path add the headers. Then remove the xfail from `test_security_headers_on_413`. |
| F2 | Low (defence in depth) | `redact_processor` in `backend/core/logging.py` (via `scrub_mapping` and `is_secret_name` in `backend/core/redaction.py`) misses four cases: (a) non-string values such as exception objects and `bytes`, which the JSON renderer prints with `repr()` and so never scrubs; (b) a secret query parameter inside a URL string, unless its value is also an env secret; (c) key names such as `private_key`, `credentials` and `X-Goog-Api-Key` (`api-key` is matched only as an exact name). **No current leak:** every key env var matches the secret-name pattern, so its value is scrubbed wherever it appears in a string. Connectors also log `redact_url(...)` and `type(exc).__name__`. | Convert non-primitive values to `str` (decode bytes) before scrubbing. Apply URL query redaction to string values that contain `?`. Widen the name match (`api-key`, `private_key`, `credential`). Then remove the 4 xfail markers in `core/tests/test_log_redaction.py`. |
| F3 | Low (CI hygiene); no real secret | gitleaks flags 4 items: (1–2) `backend/core/tests/test_http_and_limits.py:69,76`, a dummy `secret-key-…` test value; (3) `backend/tests/factories.py:19`, the test user password; (4) a third-party, public Cloudflare Web Analytics beacon token inside a fetched web page stored under `backend/var/storage/snapshots/web_search/` (git-ignored, not our credential). Items 1–3 are tracked files, so the CI gitleaks job (`.github/workflows/security.yml`) may fail on them. | Add these two test files (or the exact values) to the allow-list in `.gitleaks.toml`, or build the values at runtime as the new tests do. No rotation is needed. |
| F4 | Info | `manage.py check --deploy` on production settings with dummy env vars reports only `security.W021` (`SECURE_HSTS_PRELOAD` not set). The other 73 warnings are drf-spectacular schema notes, not security issues. | Accepted for now. Set preload only once the production domain is final. |
| F5 | Info | Bandit warns that the `# nosec B105` comments in `backend/core/exceptions.py` (lines 79–94) suppress nothing. | Optional tidy-up: remove the unneeded `nosec` comments. |

**Recorded exceptions:** F1 and F2 are tracked as strict xfail tests, so they will flag when fixed. F3 items are false positives. F4 is accepted. No dependency advisories exist in production or dev dependencies, so no dev-only exception is needed.

## 4. Open items

1. **Staging header check:** §15 asks for an automated header check against staging. No staging environment or reverse-proxy config exists yet (`infra/` has only local Docker files), so the check ran in-process only. When staging exists, re-run it there and check the add-in's separate CSP (§8).
2. Fix F1 (header middleware order) and remove the xfail.
3. Fix F2 (log redaction gaps) and remove the 4 xfails.
4. Allow-list the F3 test placeholders in `.gitleaks.toml` so CI gitleaks passes.
5. Optional: add a gateway test asserting that `tools` and `tool_choice` are never sent to the model, as a regression guard for the "no tool calls" check.

## Controls audit (security.md §3–§13), 10 Dec 2026

Fixed in this audit (each with tests in `backend/core/tests/test_controls_*.py`):

| Control | Severity | Fix |
| --- | --- | --- |
| Max 3 active estimates per user (§11) | High | Enforced: `429 rate_limited` with `Retry-After`; setting `MAX_ACTIVE_ESTIMATES_PER_USER` |
| Auth throttle bypass by forged `X-Forwarded-For` | High | DRF `NUM_PROXIES` set; forged header no longer resets the per-IP limit |
| Production JWT key fell back to `SECRET_KEY`; secure cookies could be disabled by env | High | Separate `JWT_SIGNING_KEY` required; start-up checks in `core/settings_checks.py` |
| Admin login had no throttle or audit; `is_staff` alone granted access | High | Throttled and audited admin login; admin role required (`core/admin_site.py`) |
| Role changes in Django admin not audited | High | `user.role_changed` audit event with old and new roles |
| Assumption / SAM / SOM edits audited without old and new values | Medium | Old and new values recorded |
| Audit IP hash used the client-controlled left-most `X-Forwarded-For` entry | Medium | Uses the proxy-appended address |
| Password similarity check ignored `display_name` | Medium | Added |
| Snapshot download `nosniff` relied only on middleware | Low | Explicit header |
| Log redaction gaps (exceptions, bytes, keys in URLs, more secret names) | Low | Fixed in `core/redaction.py`; log-capture xfails removed |
| 413 response lacked security headers | Low | Body-size middleware moved after the header middleware |
| Gitleaks false positives on test placeholders | Low | `.gitleaks.toml` allow-list; `backend/var/` excluded |

Open items:

| Item | Severity | Where |
| --- | --- | --- |
| No per-account login lockout (only 30/min per IP) | Medium | `apps/accounts/views.py` |
| ~~Separate app and migration database roles~~ Fixed 11 Dec 2026: `infra/postgres/app_role.sql`, `setup_db_roles`, `DATABASE_OWNER_URL`. Remaining: production must set `DATABASE_URL` to the app role and give the owner URL only to migration and prune jobs | Done | `infra/postgres` |
| Redis TLS (`rediss://`) not enforced in production | Medium | `config/settings/production.py` |
| Docs say extra estimates queue; code returns 429 (`api_contracts.md` §4.1 needs a 429 row) | Low | docs |
| Export and snapshot download tokens share one signing salt | Low | `core/storage.py` |
| Idempotency-Key check-then-set race (two simultaneous duplicates can both create) | Low | estimates and exports views |
| Password changes in Django admin not audited | Low | `apps/accounts/admin.py` |
| No Dependabot/Renovate configuration | Low | `.github` |
| `SECURE_SSL_REDIRECT` also redirects plain-HTTP health probes | Low | `config/settings/production.py` |

Not applicable yet: Entra/OIDC, admin SSO, Key Vault, Azure Blob signed URLs, archive and template audit events.
