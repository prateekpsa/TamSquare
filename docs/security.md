# Security — TamSquare

Status: Draft for approval · Version 0.2 · 10 Dec 2026

This document defines the security controls for the TAM agent. Every item is a build requirement and has a test or review step in `build_plan.md`.

Related documents: `architecture.md`, `api_contracts.md` (§2–3 auth and roles), `database_schema.md`.

---

## 1. What we protect

| Asset | Why it matters | Classification |
| --- | --- | --- |
| Market questions and estimates | Can reveal client strategy, deals or product plans | Internal; Confidential when flagged |
| Assumptions edited by analysts | Often encode client or internal knowledge | Internal / Confidential |
| Data-source API keys, LLM keys, Entra client secret | Abuse, quota theft, impersonation | Secret |
| User identities and roles | Access control | Internal |
| Fact ledger and snapshots of public data | Integrity of estimates; mostly public content | Internal (integrity-critical) |
| Audit log | Accountability | Internal (integrity-critical) |

## 2. Main threats

| Threat | Where | Control (section) |
| --- | --- | --- |
| Server-side request forgery through the web fetcher | Evidence pipeline, published-figure URLs | §6 |
| Prompt injection in fetched pages or reports | LLM extraction and narrative | §7.2 |
| AI-invented numbers presented as facts | Narrative, extraction | §7.3 |
| Leaking confidential questions to free AI tiers that train on inputs | LLM gateway | §7.1 |
| Broken access control / IDOR on estimates and facts | API | §3 |
| Token theft through XSS | Web app | §4, §8 |
| CSRF on cookie-authenticated endpoints | Web app | §4 |
| Secret leakage in code, logs or the database | Everywhere | §5, §9 |
| Tampering with ledger or audit records | Database | §10 |
| Exhausting free API quotas (ours or a source's) | Connectors, API | §11 |
| Vulnerable dependencies | Build | §12 |

---

## 3. Authorisation

1. **Backend enforces everything.** Every view has explicit DRF permission classes; there is no default-allow. The frontend hides actions only for usability.
2. **Roles** (Django groups): `viewer`, `analyst`, `admin`. Matrix in `api_contracts.md` §3. New users get `viewer` until assigned another role by an admin (or, once Entra is added (AD-13), by an Entra group mapping configured in settings).
3. **Object-level checks.** `CanViewEstimate` and `IsEstimateOwnerOrAdmin` run on every estimate-scoped route, including nested routes (assumptions, method tree, exports, events). Querysets are filtered by visibility first, so a hidden object returns `404`, not `403`.
4. **Confidential estimates** are visible only to their creator and admins, and are excluded from templates, benchmark runs and cross-estimate fact suggestions.
5. **UUIDs** for all public identifiers prevent enumeration; access control never relies on them being secret.
6. **Admin actions** (source enable/disable, template changes, role changes) are audited.

Tests: a permission test matrix covers every endpoint × role × ownership case (owner, other user, admin, anonymous).

---

## 4. Authentication and session handling

### 4.1 Web app (cookie-based)

- **Current: local email + password sign-in** (`POST /auth/login`, AD-13):
  - Passwords hashed with Django's default hasher (PBKDF2-SHA256); never logged or returned.
  - Password validators: minimum 12 characters, not similar to the email or name, not a common password, not all digits.
  - No self-registration. An admin creates or updates users and sets their role with `python manage.py create_local_user --email ... --name ... --role viewer|analyst|admin`; the password comes from a prompt (or `TAMSQUARE_NEW_USER_PASSWORD` for scripts), never the command line.
  - A failed sign-in (unknown email, wrong password, inactive user) returns `401` with one generic message, so it does not reveal which accounts exist. Every attempt is audited: `auth.login`, `auth.login_failed`, `auth.logout`.
  - Auth endpoints are throttled at 30/minute per client IP.
  - Login requires the CSRF token (§4.2), so a third-party page cannot sign a user in.
  - No MFA until Entra is added: do not expose the app outside the company network.
- **Planned: Microsoft Entra ID** with OIDC Authorization Code + PKCE; `state` and `nonce` validated; `next` redirect accepted only as a relative path. It will issue the same cookies; local sign-in then becomes switchable off per environment.
- After sign-in the backend issues its own JWTs (djangorestframework-simplejwt):
  - Access token: 10 minutes, cookie `tam_access`, `HttpOnly; Secure; SameSite=Lax; Path=/`.
  - Refresh token: 8 hours, cookie `tam_refresh`, `HttpOnly; Secure; SameSite=Strict; Path=/api/v1/auth/`, rotated on every use, old token blacklisted. The path covers `/auth/refresh` and `/auth/logout`, which both need it.
  - `Secure` is controlled by `AUTH_COOKIE_SECURE` (default `True`; `False` only in local development settings over plain HTTP).
- **Tokens are never stored in localStorage or sessionStorage** and are never readable by JavaScript.
- Logout blacklists the refresh token and clears both cookies.
- **Refresh-token reuse detection:** a validly signed, unexpired refresh token that is presented after it was rotated or logged out is treated as theft. All refresh tokens of that user (web and add-in) are blacklisted, the event `auth.refresh_reuse_detected` is audited (jti only, never the token) and the cookie flow clears both cookies. The response is the same generic `401`. Expired, malformed or forged tokens are just rejected. Access tokens already issued live out their 10 minutes. Two tabs refreshing at the same moment with the same cookie look like reuse and sign the user out everywhere; add a short grace window if this proves a problem.
- On page load the app calls `GET /auth/me`; protected routes render a loading state until it resolves, so unauthorised pages never flash.
- Frontend requests use `credentials: "include"`.

### 4.2 CSRF

- Django CSRF protection is on for all cookie-authenticated unsafe methods (`POST`, `PUT`, `PATCH`, `DELETE`).
- The app fetches `GET /auth/csrf` once, then sends the `X-CSRFToken` header.
- `CSRF_COOKIE_SECURE=True`, `CSRF_TRUSTED_ORIGINS` set to the exact app origin.

### 4.3 Excel add-in and MCP (bearer tokens)

**Current: interim local bearer mode for the Excel add-in** (AD-14, `api_contracts.md` §2.2). MCP bearer access still waits for Entra.

- The add-in signs in with the same local email + password (`POST /auth/addin/token`): same generic `401`, `auth` throttle (30/minute per IP) and audit events (`auth.login` / `auth.login_failed` with `{"client": "addin"}`) as the web sign-in.
- The backend returns an access token (10 minutes) and a refresh token (8 hours) in the response body (`Cache-Control: no-store`). `POST /auth/addin/refresh` rotates the refresh token and blacklists the used one; reuse returns `401` and revokes all of the user's sessions (see §4.1).
- Add-in tokens have their own token types (`addin_access`, `addin_refresh`) and audience (`aud: tamsquare-addin`). Bearer authentication accepts only add-in access tokens, and cookie authentication rejects them, so a stolen cookie token cannot be replayed as a bearer token and vice versa.
- The add-in keeps tokens in memory only (never `localStorage`, `sessionStorage` or Office settings) and signs in again when the task pane reloads.
- **Workbook permission:** the manifest requests `ReadWriteDocument`, wider than needed (the add-in reads cells and never writes). With `ReadDocument` only, Excel desktop could not start the custom functions in the shared runtime, and the Refresh action also needs it (tested 11 Dec 2026). The add-in has no code that writes to the workbook; keep it that way, and revisit if the runtime is split.
- Bearer requests skip CSRF; a request carrying both `Authorization: Bearer` and the `tam_access` cookie returns `401`.
- Code: `apps/accounts/auth/bearer.py`, `apps/accounts/addin_views.py`.

**Planned: Entra ID** (replaces the local add-in tokens; AD-13, AD-14):

- Office SSO (`OfficeRuntime.auth.getAccessToken`) obtains an Entra token for this API's app registration; MCP clients use Entra OAuth.
- The API validates signature (JWKS, cached), issuer, audience, tenant ID, expiry and `scp`/`roles` on every request.
- The add-in keeps the token in memory only and calls only our backend, never data sources directly.
- Bearer-authenticated requests are exempt from CSRF (no ambient credentials) and are rejected if they also carry session cookies, to avoid mixed-mode confusion.

### 4.4 CORS

- Web app is served from the same origin as the API: no CORS needed.
- The Excel add-in origin is the only allowed cross-origin caller: `CORS_ALLOWED_ORIGINS` lists its exact HTTPS origin; `CORS_ALLOW_CREDENTIALS=False` (bearer only). Wildcards are never used.
- Set the add-in origins in `ADDIN_ALLOWED_ORIGINS` (local default `https://localhost:3000`). CORS applies to `/api/v1/` only, with methods `GET`, `POST`, `PATCH`, `PUT` and headers `Authorization`, `Content-Type`, `Idempotency-Key`.

---

## 5. Secrets management

| Rule | Detail |
| --- | --- |
| Storage | Production: Azure Key Vault (assumed), injected as environment variables at start-up. Development: `.env` file, git-ignored. |
| Repository | `.env`, `*.pem`, `*.key` in `.gitignore`; `backend/.env.example` and `frontend/.env.example` list variable names with dummy values only. Secret scanning (gitleaks) runs in CI and as a pre-commit hook. |
| Database | Data-source keys are never stored in the database; `sources_datasource.api_key_env_var` stores only the variable name. |
| Redaction | Connectors strip key parameters (`key`, `api_key`, `UserID`, `registrationkey`, `subscription-key`, `app_key`) from URLs and headers before saving snapshots or logging. Unit-tested per connector. |
| Rotation | Keys rotated at least every 6 months and immediately on suspected exposure; rotation is a config change, no code change. |
| Frontend | No secrets in the frontend bundle; Vite exposes only `VITE_`-prefixed, non-secret values. |

---

## 6. Safe web fetching (SSRF protection)

All outbound requests to URLs that come from search results, LLM output or user input go through `evidence/fetcher.py`. Connector calls to fixed, known API hosts go through the same HTTP client with a host allow-list.

1. Scheme must be `https`. Ports 443 only.
2. Resolve DNS first; reject if any resolved address is private, loopback, link-local, multicast, reserved, or a cloud metadata address (`169.254.169.254`, `fd00:ec2::254`), for IPv4 and IPv6.
3. Connect to the vetted IP (pinning), so DNS rebinding cannot swap the target.
4. Follow at most 3 redirects, repeating checks 1–3 for each hop.
5. Limits: 10 seconds connect + read, 5 MB body, allowed content types `text/html`, `application/pdf`, `text/plain`, `application/json`.
6. No cookies, no credentials, no forwarding of user headers. Identifying `User-Agent` with a contact address.
7. Per-domain pacing (minimum 2 seconds between requests to the same domain) and `robots.txt` respected.
8. Workers that fetch the open web run with outbound network rules that block internal address ranges (defence in depth).

Tests cover each blocked address class, redirects to internal addresses, DNS rebinding simulation, oversize bodies and disallowed content types.

---

## 7. AI-specific controls

### 7.1 Model routing and data handling

| Estimate confidentiality | Allowed models |
| --- | --- |
| `public` | Free hosted tiers (Groq, Gemini free tier), paid tiers, local model |
| `internal` | Paid no-training tiers or local model. Free tiers only if the provider states inputs are not used for training. |
| `confidential` | Local model (Ollama: on the developer machine in local development; on our own server in staging and production) or the pinned OpenAI model (gpt-5.4-nano, paid API, no training on inputs by default). No other hosted provider. |

- Routing is enforced in the LLM gateway wrapper, not by convention: a call without a confidentiality level is refused.
- Prompts and completions are not logged in full. Logs keep model name, token counts, latency and a hash of the prompt.
- Gemini's free tier uses inputs to improve Google products, so it is limited to `public` estimates.

### 7.2 Prompt injection

- Fetched pages, reports and search snippets are passed to the model as quoted data inside clearly delimited blocks, with a system instruction that content inside them is data only.
- The extraction step can only return a fixed Pydantic schema (value, unit, scope, period, quote, page). Free text outside the schema is discarded.
- The model has no tools that act on the outside world during extraction; the agent's tools are read-only lookups.
- Extracted values must appear in the quote, and the quote must appear in the fetched text (exact match after whitespace normalisation).

### 7.3 Number integrity

- Citation validator: no numeral outside a placeholder in any narrative (see `architecture.md` §2).
- Tier D facts cannot set a central value (service-layer check + tests).
- The calculator is deterministic and has no network or AI access.

---

## 8. Web application security

- **XSS:** React escapes by default. The only HTML rendered is the server-sanitised narrative (allow-list sanitiser, no `script`, `style`, event handlers or `javascript:` URLs). External links open with `rel="noopener noreferrer"`.
- **Security headers** (Django middleware and/or reverse proxy):
  - `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`
  - `Strict-Transport-Security: max-age=31536000; includeSubDomains`
  - `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` disabling unused features.
  - The Excel add-in pages use a separate CSP that allows the Office.js host and `frame-ancestors` for Office origins only. Django does not serve those pages (the add-in host does: webpack dev server locally, a static host in production), so that CSP is set there, not in Django: `script-src 'self' https://appsforoffice.microsoft.com`, `connect-src 'self'` plus the API origin and `appsforoffice.microsoft.com`, `object-src 'none'`, and a `frame-ancestors` header limited to Office hosts (never `*`, no `X-Frame-Options`). `addin/csp.js` is the source for the `<meta>` policy and the dev-server headers; the production header set is in `addin/README.md`.
  - API responses to add-in bearer calls get the Django policy above like every other response (`frame-ancestors 'none'`, `nosniff`); bearer mode sets no cookies. CORS exposes only `X-Request-ID` and `Retry-After` to the add-in.
- **Forms:** client-side Zod validation for usability; server-side serializer validation is authoritative. Submit buttons disable while pending; `Idempotency-Key` prevents duplicate estimates.
- **Destructive actions** (cancel estimate, disable a source) require a confirmation dialog.

---

## 9. Input validation and error handling

- Every endpoint validates through DRF serializers: types, lengths, enums, ranges, ISO codes, URL scheme.
- Request bodies limited to 64 KB (`DATA_UPLOAD_MAX_MEMORY_SIZE`). No file uploads in the current scope.
- Errors use the envelope in `api_contracts.md` §1.2. `DEBUG=False` in every non-local environment; a custom exception handler maps exceptions to safe messages and logs the detail with the request ID.
- Database queries only through the ORM or parameterised SQL; no string-built SQL.

---

## 10. Logging, audit and data integrity

- **Structured logs** (structlog, JSON): request ID, user ID, route, status, latency. Never: tokens, cookies, API keys, Entra secrets, full prompts, raw IP addresses (salted hash only).
- **Audit events** for: sign-in, estimate create/cancel/archive, code confirmation, assumption and SAM/SOM edits (old and new values), exports created and downloaded, published figures added, source enabled/disabled, role changes.
- **Audit table is append-only:** the runtime database role (`tamsquare_app`) has only `SELECT` and `INSERT` on `audit_auditevent` (`infra/postgres/app_role.sql`, applied by `manage.py setup_db_roles` and re-checked by audit migration 0003), and a database trigger blocks `UPDATE` and `TRUNCATE` for every role. Deletion is possible only through the retention job `manage.py prune_audit_events`, which runs as the owner role in a transaction that sets `tamsquare.audit_prune = 'on'`; the trigger allows only rows older than 730 days. Audit IP hashes must be 64 lowercase hex characters (CHECK constraint).
- **Ledger integrity:** facts are superseded, never edited or deleted; snapshots are stored with SHA-256 hashes and re-verified when downloaded.
- **Retention (proposal, confirm in Phase 0):** audit 2 years (enforced by `prune_audit_events`, run daily from a scheduled job; `AUDIT_RETENTION_DAYS`, minimum 730); unreferenced snapshots 90 days; export files 7 days; LangGraph checkpoints 30 days after completion.

---

## 11. Rate limiting and abuse

- Per-user DRF throttles (see `api_contracts.md` §10) backed by Redis.
- Per-source outbound token buckets keep usage within each provider's published limits (for example SEC 10 requests/second, BEA 100 requests/minute, OECD about 60 downloads/hour).
- Estimate concurrency: at most 3 running estimates per user; further requests queue.
- Auth endpoints limited per IP.

---

## 12. Dependencies and build

- Pinned dependencies: `uv` lock file (backend), `package-lock.json` (frontend, add-in).
- CI runs `pip-audit`, `npm audit --omit=dev`, Bandit (Python), oxlint, gitleaks, and a license check.
- Container images (if used) are built from slim official bases and scanned before release.
- Dependabot or Renovate for update PRs; security updates merged within 7 days for high severity.

---

## 13. Deployment hardening

| Setting | Value |
| --- | --- |
| `DEBUG` | `False` outside local development |
| `SECRET_KEY` | From secret store; unique per environment |
| `ALLOWED_HOSTS` | Exact host names |
| `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE` | `True` |
| `SECURE_PROXY_SSL_HEADER` | Set only behind a trusted proxy |
| Database | TLS required; runtime app role (`DATABASE_URL`) without superuser, DDL or audit `UPDATE`/`DELETE`; separate owner/migration role (`DATABASE_OWNER_URL`) given only to the migration and retention jobs |
| Redis | TLS and password/ACL; not exposed publicly |
| Object storage | Private container; access only through short-lived signed URLs |
| Admin site | Served at a non-default path, staff + admin role required, SSO only |
| Network | Database, Redis, SearXNG and Ollama on private network only |
| Local Docker | Postgres, Redis and SearXNG ports published on `127.0.0.1` only, never `0.0.0.0`. Database and Redis passwords come from the git-ignored `.env`, not hard-coded in `docker-compose.dev.yml`. Data in named volumes, which are local and never committed. |
| Local Ollama | Listens on `localhost:11434` (default). Do not set `OLLAMA_HOST=0.0.0.0`; Ollama's API has no authentication. |

---

## 14. Data sources and licences

- Each `data_source` records its licence and attribution text; exports include an attribution section.
- Published research from large firms is used for market research as confirmed by the team (10 Dec 2026). The tool stores the figure, its quote, report title, publisher, date, page and link, and always shows attribution.
- Redistribution terms (for example UN Comtrade and OECD) are checked before any data leaves the organisation in bulk.

---

## 15. Security testing checklist (per release)

- [ ] Permission matrix tests pass for every endpoint × role × ownership.
- [ ] SSRF test suite passes.
- [ ] Prompt-injection fixtures (pages with hidden instructions) produce no tool calls and no unquoted numbers.
- [ ] Citation validator rejects narratives with unbound numbers.
- [ ] No secrets in logs (log capture test with real-looking keys).
- [ ] Security headers present (automated check against staging).
- [ ] Dependency and secret scans clean, or exceptions recorded.
- [ ] Confidential estimate reaches only the local model or the pinned OpenAI model (`gpt-5.4-nano`, paid API, no training on inputs), never any other hosted provider (routing test).

## 16. Incident response (summary)

1. Revoke or rotate affected keys and tokens (Key Vault, Entra).
2. Disable affected sources or features through admin settings.
3. Preserve logs and audit records.
4. Notify the project owner and the company security contact within one business day.
5. Write a blameless post-incident review with fixes added to the build plan.
