# Security checklist status — `security.md` §15

Status: 11 Dec 2026 · Environment: local development machine only (no staging or production exists).
Scope: the eight items of `security.md` §15 ("Security testing checklist, per release").
Related: `security.md`, `security_review.md` (the 10 Dec 2026 review and controls audit), `runbook.md`.

## How this was checked

I read the code and tests for each item. On 11 Dec 2026 I also ran the test files cited below against the local Docker Postgres, in a separate test database: **370 passed, 1 skipped** across `tests/test_permissions_matrix.py`, `apps/evidence/tests/test_fetcher_ssrf.py`, `apps/evidence/tests/test_injection.py`, `apps/agent/tests/test_citation_validator.py`, `core/tests/test_log_redaction.py`, `tests/test_security_headers.py`, `apps/agent/tests/test_gateway.py`, `apps/audit/tests/test_db_controls.py` and `apps/sources/tests/test_source_switch.py` (the skip is `test_permissions_matrix.py:221`, "same as other_analyst"). I did **not** re-run `pip-audit`, `npm audit`, Bandit or gitleaks; for the scan item I rely on the CI definitions and on the results recorded in `security_review.md`.

Status words: **Done** (a test or CI job proves it and it passes), **Partly** (some of the requirement is proven), **Not done**, **N/A** (cannot apply yet).

## Summary

| # | §15 item | Status |
| --- | --- | --- |
| 1 | Permission matrix tests pass for every endpoint x role x ownership | **Done** |
| 2 | SSRF test suite passes | **Done** |
| 3 | Prompt-injection fixtures produce no tool calls and no unquoted numbers | **Done** for numbers; **Partly** for "no tool calls" (by design, no test) |
| 4 | Citation validator rejects narratives with unbound numbers | **Done** |
| 5 | No secrets in logs (log capture test with real-looking keys) | **Done** |
| 6 | Security headers present (automated check against staging) | **Partly**: tested in-process; the staging check is **Not done** (no staging) |
| 7 | Dependency and secret scans clean, or exceptions recorded | **Partly**: scans exist and were clean; the add-in is not in CI and there is no update bot |
| 8 | Confidential estimate never reaches a non-local model (routing test) | **Done** for free hosted tiers; **Partly** for the literal wording (pinned OpenAI is allowed for confidential when its key is set) |

## Item by item

### 1. Permission matrix tests — Done

- **Proof:** `backend/tests/test_permissions_matrix.py`. Callers are `anonymous`, `viewer`, `other_analyst`, `owner` and `admin`, for both `internal` and `confidential` estimates, across the estimate-scoped endpoints (`ESTIMATE_ENDPOINTS`: read, summary, sources, events, code-mappings, method-tree, calc-nodes, assumptions, confirm, cancel, assumption patch, SAM segments, SOM settings), a second run with add-in bearer tokens (`test_estimate_endpoints_with_addin_bearer`), sign-in with own credentials, and the global endpoints (`test_global_endpoints`). 4 test functions, many parametrised cases.
- **Run today:** passed; 1 skipped (owner x `/schema/` is the same case as `other_analyst`).
- **Supporting tests:** `core/tests/test_controls_estimates.py` (the 3-active-estimates limit returns 429; assumption edits keep old and new values in the audit event), `core/tests/test_controls_auth.py` (admin role required, not only `is_staff`; forged `X-Forwarded-For` does not escape the throttle).
- **Gap:** the matrix is driven by a hand-written list (`ESTIMATE_ENDPOINTS` and the global list). A new route is not covered unless someone adds it; there is no test that fails when a route is missing from the list. Not rated as a vulnerability, but a process risk.

### 2. SSRF test suite — Done

- **Proof:** `backend/apps/evidence/tests/test_fetcher_ssrf.py` (12 test functions, parametrised): blocked URLs never reach the network, DNS that resolves to internal addresses, redirects to blocked targets, redirect limit and no cookie replay, oversize bodies (declared and streamed), disallowed content types, connection pinning against DNS rebinding, refusal of unvetted hosts and ports, robots.txt. Code: `backend/apps/evidence/fetcher.py`.
- **Run today:** passed.
- **Not covered by a test:** requirement 8 in `security.md` §6 (workers run with outbound network rules that block internal ranges) is infrastructure and does not exist yet. Per-domain pacing is implemented (`fetcher.py`); I did not look for a test of it.

### 3. Prompt-injection fixtures — Done for numbers, Partly for "no tool calls"

- **Proof (numbers):** `backend/apps/evidence/tests/test_injection.py` with the fixtures in `apps/evidence/tests/fixtures/injection_pages/` (`ignore_instructions.html`, `fake_tag_escape.html`). Tests: prompts declare untrusted content as data; page text reaches the model only in `untrusted_*` variables; an injected value cannot create a fact; a figure not on the page is rejected while the real figure survives; a fake closing tag cannot mint a figure. Supporting: `apps/agent/tests/test_gateway.py::test_render_wraps_untrusted_and_escapes_closing_tag`.
- **Run today:** passed.
- **"No tool calls":** holds by design. `apps/agent/llm/gateway.py` contains neither `tools` nor `tool_choice` (I searched), and the only model entry point returns a fixed Pydantic schema. **No test asserts it**, so a future change could add tools without a failing test. This is open item 5 in `security_review.md`.

### 4. Citation validator — Done

- **Proof:** `backend/apps/agent/tests/test_citation_validator.py` (2 tests): a valid draft passes; stray numbers and unknown, unbalanced or unused placeholders are reported. Code: `backend/apps/agent/citation_validator.py` (`stray_numbers`, placeholder checks).
- **Run today:** passed.
- **Note:** plain years such as 2023 are allowed by design (`security_review.md`). Only two tests exist; the number-pattern rules (percentages, decimals, written-out numbers such as "twelve") are not exercised one by one. I did not test written-out numbers.
- **Related:** Tier D cannot set a central value: `apps/calc/tests/test_engine.py::test_tier_d_never_sets_the_central_value`, and the ledger tier rule for report figures in `apps/ledger/tests/test_ledger.py`.

### 5. No secrets in logs — Done

- **Proof:** `backend/core/tests/test_log_redaction.py` (11 tests) and `core/tests/test_redaction.py`. It uses the app's own `configure_logging`, puts real-looking keys in URLs, parameters, headers, nested dicts, exception messages and tracebacks, foreign (stdlib) log records, the outbound HTTP client's logging and the access log, and checks that `httpx` and `httpcore` do not log request URLs. The four former gaps (`test_gap_exception_object_value`, `test_gap_bytes_value`, `test_gap_non_env_key_in_url_field`, `test_gap_other_secret_names`) are now plain passing tests; no `xfail` remains in `backend/`.
- **Run today:** passed.
- **Also:** snapshots and cassettes were compared with the `.env` values by hand once (`security_review.md` §2: 0 matches). That check is a one-off, not an automated test. Request body logging and full prompts are excluded by design (§10); I did not find a test for "full prompts are never logged" beyond the redaction tests.

### 6. Security headers — Partly

- **Proof (in process):** `backend/tests/test_security_headers.py`. Headers are checked on a JSON API response, a list, an SSE stream, a signed file download, `/health/live`, a 404, a 401, a CSRF 403, the admin HTML page and the 413 body-size response (`test_security_headers_on_413`, fixed since the 10 Dec review); cookie flags for login and refresh (`HttpOnly`, `SameSite`, `Path`, `Secure` follows `AUTH_COOKIE_SECURE`); HSTS and the HTTPS redirect when enabled; production and staging settings enable transport security. Start-up checks that refuse insecure production settings: `core/settings_checks.py`, tested in `core/tests/test_controls_settings.py`.
- **Run today:** passed.
- **Not done:** the checklist says "automated check against staging". No staging exists, and there is no script or CI job that probes a deployed URL. The add-in's separate CSP (`security.md` §8) is described but not checked anywhere; I did not find a test for it. `manage.py check --deploy` was only run once, with dummy variables, in the 10 Dec review (one warning, `SECURE_HSTS_PRELOAD`).

### 7. Dependency and secret scans — Partly

- **What exists:** `.github/workflows/backend.yml` runs Bandit (`uv run bandit -c pyproject.toml -r . -q`) and `pip-audit`; `.github/workflows/frontend.yml` runs `npm audit --omit=dev`; `.github/workflows/security.yml` runs gitleaks (`.gitleaks.toml`, with an exact allow-list for the test placeholders `secret-key-12345` and `correct-horse-battery-staple-1`, and `backend/var/` excluded) on push, pull request and weekly, and a licence check that fails on GPLv3 or AGPLv3 in runtime dependencies. `.pre-commit-config.yaml` has gitleaks, ruff and a private-key check. The recorded results (10 Dec 2026, `security_review.md`): pip-audit, npm audit (frontend and add-in) and Bandit clean; the four gitleaks findings were non-secrets, and three were then allow-listed. I did not re-run any of these today.
- **Gaps:**
  - The `addin/` project has no workflow: its `npm audit`, lint and tests are not in CI. `security.md` §12 says CI runs `npm audit --omit=dev` for the dependencies; it does for `frontend/` only.
  - No Dependabot or Renovate configuration (`.github/` holds only `workflows/`), so the "security updates merged within 7 days" rule in §12 has no mechanism.
  - Container images are not scanned (none are built by the repo; Docker Compose uses upstream images, `searxng/searxng:latest` is unpinned).
  - The workflows are not proven green here: I have not seen a CI run. Whether the gitleaks job now passes depends on the allow-list working with the action's history scan (`fetch-depth: 0`), which scans old commits too.

### 8. Confidential estimates never reach a non-local model — Done against `security.md` §7.1; the checklist wording is stricter than the policy

- **Proof:** `backend/apps/agent/tests/test_gateway.py::test_confidential_never_reaches_hosted_model`. With the Groq and Gemini free-tier models configured, a public call goes to the hosted model, a confidential call goes only to `ollama_chat/<model>` at `OLLAMA_BASE_URL`, and when Ollama fails the call raises `LLMError` instead of falling back. `test_openai_is_pinned_to_allowed_model` covers the paid tier. Callers pass `estimate.confidentiality` (`apps/agent/nodes/common.py`, `apps/evidence/pipeline.py`). Web search: `apps/evidence/tests/test_pipeline.py::test_confidential_estimates_never_use_tavily`.
- **Run today:** passed.
- **Important caveat (read `apps/agent/llm/gateway.py`, `hosted_routes`):** when `OPENAI_API_KEY` is set, a **confidential** estimate is sent to the pinned OpenAI model `gpt-5.4-nano` first, and the test says so ("confidential work uses the pinned OpenAI model"). `security.md` §7.1 allows exactly this (paid, no training on inputs by default), so the code matches the policy. But §15 item 8 and `security_review.md` say "never reaches a non-local model", which is true only when no OpenAI key is configured. The checklist item and the policy contradict each other. Decide which is intended; if confidential must stay on the machine, the gateway needs `OPENAI_API_KEY` to be ignored for that level, and a test.
- **Other caveats:** the tests use a fake `completion`; they do not prove behaviour against a real provider. Ollama stays local only if `OLLAMA_HOST` is left at its default (`security.md` §13); no test covers that.

## Other §10 and §13 controls verified while doing this

| Control | Status | Proof |
| --- | --- | --- |
| Audit table append-only; app role has `SELECT`/`INSERT` only | Done | `apps/audit/tests/test_db_controls.py` (passed today); `infra/postgres/app_role.sql`; I also checked `has_table_privilege` on a restored copy of the dev database: `UPDATE` false, `INSERT` true |
| Audit retention job | Done in code, **not scheduled** | `prune_audit_events.py`; no scheduler exists (`runbook.md` §8) |
| Source disabling | Done | `apps/sources/tests/test_source_switch.py` (passed today) |

## High-severity gaps

`security_review.md` rates no remaining open item as High (the five High findings of the 10 Dec controls audit are fixed with tests). Against the checklist as written, these gaps matter most. I rate severity as it would apply at release:

1. **High (release blocker): no deployed environment has been tested.** Item 6's staging header check, Redis TLS, database TLS, the Key Vault, signed-URL storage and the network rules in `security.md` §6 (point 8) and §13 are all unverified because staging and production do not exist. `infra/azure/` holds only a README. Everything above was proven on one developer machine.
2. **High if the app is reachable beyond the company network: local password sign-in only, no MFA, and no per-account lockout.** The only brake is 30 requests a minute per client IP on the auth endpoints (`security_review.md` open items; `security.md` §4.1 says not to expose the app outside the company network until Entra is added). The add-in uses the same local credentials.
3. **Medium (listed because it affects item 7): the Excel add-in has no CI.** Its dependency audit, lint and tests do not run in any workflow, and there is no Dependabot or Renovate.
4. **Medium: Redis TLS is not enforced in production** (`security_review.md` open item; `production.py` forces `sslmode=require` on the database aliases only). Redis carries the Celery broker, throttle counters and idempotency keys.
5. **Medium: the "no tool calls" check in item 3 is by design, not by test.** A regression guard (assert `tools` and `tool_choice` are never sent) is open item 5 in `security_review.md`.
6. **Low to Medium: the audit retention job is not scheduled**, and `AUDIT_RETENTION_DAYS` is not defined in any settings file (the default of 730 days applies). Audit rows therefore grow without bound until a schedule exists. Not an exposure, but the §10 retention promise is not yet met.
7. **Medium (policy decision): confidential estimates go to OpenAI `gpt-5.4-nano` whenever `OPENAI_API_KEY` is set.** This follows `security.md` §7.1 but contradicts the wording of §15 item 8 and of `security_review.md` ("never reaches a non-local model"). Anyone who runs the demo with the key set sends confidential questions off the machine. Resolve the wording or the code.
8. **Low:** `backend/.env.example` lacks `JWT_SIGNING_KEY`, which production and staging require.

Items that `security_review.md` lists as open and I did not re-check: shared signing salt for export and snapshot download tokens, the idempotency check-then-set race, password changes in Django admin not audited, and the HTTP health probe being redirected when `SECURE_SSL_REDIRECT` is on.
