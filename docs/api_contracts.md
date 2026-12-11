# API Contracts — TamSquare

Status: Draft for approval · Version 0.2 · 10 Dec 2026

REST API served by Django REST Framework. All clients (web app, Excel add-in, MCP server) use the same contracts.

Related documents: `database_schema.md` (enums and fields), `security.md` (auth and permissions detail).

---

## 1. Conventions

| Topic | Rule |
| --- | --- |
| Base path | `/api/v1` |
| Format | JSON, UTF-8; `Content-Type: application/json` |
| Field names | `snake_case` |
| IDs | UUID strings for all public resources |
| Numbers | Statistical values sent as **strings** (`"12345.678900"`) to avoid floating-point loss; clients parse with a decimal library |
| Dates | ISO 8601; timestamps in UTC with `Z` |
| Ranges | `{ "low": "…", "base": "…", "high": "…" }` |
| Pagination | Cursor based: `?cursor=…&page_size=25` (max 100) |
| Idempotency | `POST /estimates`, `POST /estimates/{id}/retry` and `POST /estimates/{id}/exports` accept an `Idempotency-Key` header (UUID); repeats within 24 hours return the original response |
| Concurrency | Assumption edits require `If-Match: "<version>"`; mismatch returns `412` |
| Request ID | Every response carries `X-Request-ID`; clients may send one |

### 1.1 List envelope

```json
{
  "results": [ ... ],
  "next_cursor": "eyJpZCI6ICIuLi4ifQ",
  "previous_cursor": null
}
```

### 1.2 Error envelope

```json
{
  "error": {
    "code": "validation_error",
    "message": "Some fields are invalid.",
    "details": { "question": ["Must be between 10 and 2000 characters."] },
    "request_id": "7f8e2c0a-4b9d-4a51-9a35-2c6e1f0d9b11"
  }
}
```

No stack traces, SQL errors, file paths or internal IDs are ever returned.

| HTTP | `code` | When |
| --- | --- | --- |
| 400 | `validation_error` | Invalid body or query parameters |
| 401 | `not_authenticated` | Missing or expired session/token |
| 403 | `permission_denied` | Authenticated but role or ownership does not allow it |
| 403 | `csrf_failed` | Cookie-authenticated unsafe request without a valid CSRF token |
| 404 | `not_found` | Resource missing **or** not visible to the caller (no existence leak) |
| 409 | `invalid_state` | Action not allowed in the estimate's current status |
| 409 | `retry_limit_reached` | The estimate has already been retried the maximum number of times (§4.7a) |
| 409 | `duplicate` | Unique constraint conflict |
| 412 | `version_mismatch` | `If-Match` does not match the current version |
| 413 | `payload_too_large` | Body over 64 KB |
| 422 | `unprocessable_question` | Question cannot be parsed into a market spec |
| 429 | `rate_limited` | Throttle exceeded; `Retry-After` header set |
| 500 | `internal_error` | Unexpected error (details only in server logs) |
| 503 | `dependency_unavailable` | A required upstream (database, queue) is down |

---

## 2. Authentication

Web sign-in is local email + password for now; Microsoft Entra ID is planned (AD-13, `adr/0013-local-sign-in-before-entra.md`).

| Client | Mechanism | Status |
| --- | --- | --- |
| Web app | Email + password sign-in (`POST /auth/login`) → backend issues JWTs in **HttpOnly, Secure** cookies. Access token: 10 minutes, `SameSite=Lax`. Refresh token: 8 hours, `SameSite=Strict`, rotated on use, cookie path restricted to `/api/v1/auth/`. Details in `security.md` §4.1. Unsafe methods require the `X-CSRFToken` header. | Current |
| Web app | Entra ID OIDC sign-in, issuing the same cookies | Planned (AD-13) |
| Excel add-in | Email + password sign-in (`POST /auth/addin/token`) → backend returns JWTs in the response body; the add-in holds them in memory only and sends `Authorization: Bearer <access>`. Access token: 10 minutes; refresh token: 8 hours, rotated on use. Add-in tokens carry `aud: tamsquare-addin`. No cookies, no CSRF. §2.2. | Current (AD-14) |
| Excel add-in, MCP | `Authorization: Bearer <Entra access token>` for this API's app registration. Validated on every request (signature, issuer, audience, expiry, tenant). No cookies. Replaces the add-in's local tokens. | Planned (AD-13, AD-14); needs Entra |

### 2.1 Auth endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/auth/csrf` | None | Sets the CSRF cookie. `204`. |
| POST | `/auth/login` | None + `X-CSRFToken` | Email + password sign-in. Sets both cookies. `200` with the `/auth/me` body. |
| POST | `/auth/refresh` | Refresh cookie | Rotates tokens; the old refresh token is blacklisted. `204` on success. |
| POST | `/auth/logout` | Refresh cookie | Blacklists the refresh token, clears cookies. `204`. |
| GET | `/auth/me` | Any | Current user and roles |
| GET | `/auth/login/entra?next=/estimates` | None | Planned (AD-13). Redirects to Entra ID (PKCE, `state`, `nonce`). `next` must be a relative path. |
| GET | `/auth/callback` | None | Planned (AD-13). Handles the OIDC response, creates/updates the user, sets cookies, redirects to `next` |

`csrf`, `login`, `refresh` and `logout` are throttled at 30/minute per client IP (`auth` scope). Their `POST` requests need the `X-CSRFToken` header; without it they return `403` `csrf_failed`. `POST /auth/refresh` with a missing, expired or already-used refresh cookie returns `401` `not_authenticated`. Presenting an already-used (rotated or logged-out) refresh token also revokes all of that user's refresh tokens, web and add-in, and clears both cookies.

`POST /auth/login` (after `GET /auth/csrf`)

```json
{
  "email": "prateek@example.com",
  "password": "correct horse battery"
}
```

→ `200` with the same body as `GET /auth/me` (below), plus `Set-Cookie` for `tam_access` and `tam_refresh`.

Unknown email, wrong password or an inactive user all return the same `401`, and the attempt is audited as `auth.login_failed`:

```json
{
  "error": {
    "code": "not_authenticated",
    "message": "Email or password is incorrect.",
    "request_id": "7f8e2c0a-4b9d-4a51-9a35-2c6e1f0d9b11"
  }
}
```

A missing or malformed field (for example an invalid email) returns `400` `validation_error`. There is no sign-up endpoint: an admin creates users, in the web app (`/admin/users`, §9.1) or with `create_local_user` (`security.md` §4.1).

`GET /auth/me` → `200`

```json
{
  "id": "1b5c…",
  "email": "prateek@example.com",
  "display_name": "Prateek",
  "roles": ["analyst"],
  "permissions": ["estimate.create", "estimate.edit_own", "export.create", "published_figure.create"]
}
```

The frontend uses `permissions` only to shape the UI; the backend enforces every check.

### 2.2 Excel add-in tokens (current, AD-14)

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| POST | `/auth/addin/token` | None (no CSRF) | Email + password sign-in for the add-in. `200` with tokens and the `/auth/me` body. No cookies. |
| POST | `/auth/addin/refresh` | Refresh token in body | Rotates tokens; the used refresh token is blacklisted. `200`. |

Both are throttled at 30/minute per client IP (`auth` scope) and send `Cache-Control: no-store`.

`POST /auth/addin/token {"email", "password"}` → `200`

```json
{
  "access": "<jwt>",
  "refresh": "<jwt>",
  "expires_in": 600,
  "user": { "id": "1b5c…", "email": "prateek@example.com", "display_name": "Prateek", "roles": ["analyst"], "permissions": ["…"] }
}
```

Bad credentials return the same generic `401` `not_authenticated` as `/auth/login`, audited as `auth.login_failed`; success is audited as `auth.login` with `{"client": "addin"}`.

`POST /auth/addin/refresh {"refresh": "<jwt>"}` → `200 {"access", "refresh", "expires_in"}`. An invalid, expired or already-used refresh token returns `401` `not_authenticated` (sign in again); a missing field returns `400`. Reusing an already-rotated refresh token also signs the user out of every session (all refresh tokens revoked).

Using the tokens:

- `Authorization: Bearer <access>` works on every `/api/v1` endpoint, with the same roles and object checks as the web app, and needs no `X-CSRFToken`.
- An expired or invalid bearer token returns `401` `not_authenticated`: refresh, then retry.
- A cookie (web) token sent as a bearer token is rejected, and an add-in token sent as a cookie is rejected.
- A request carrying both `Authorization: Bearer` and the `tam_access` cookie returns `401` `not_authenticated` (mixed mode).
- CORS (`security.md` §4.4): only the origins in `ADDIN_ALLOWED_ORIGINS`, only `/api/v1/`, methods `GET`/`POST`/`PATCH`/`PUT`, headers `Authorization`, `Content-Type`, `Idempotency-Key`, no credentials.

---

## 3. Roles and permissions

| Action | viewer | analyst | admin |
| --- | --- | --- | --- |
| View own estimates | ✓ | ✓ | ✓ |
| View estimates shared to the organisation (`confidentiality` = `public` or `internal`) | ✓ | ✓ | ✓ |
| View `confidential` estimates of others | — | — | ✓ |
| Create estimates, confirm codes, edit assumptions, SAM/SOM settings (own) | — | ✓ | ✓ |
| Cancel an estimate, retry a failed one (own; admin: any estimate) | — | ✓ | ✓ |
| Create exports | ✓ (own and shared) | ✓ | ✓ |
| Add published figures | — | ✓ | ✓ |
| Download raw snapshots | — | ✓ | ✓ |
| Manage sources, templates | — | — | ✓ |
| Read audit log | — | — | ✓ |
| Create, deactivate and change the role of users | — | — | ✓ |

Ownership rule: only the creator (or an admin) can change an estimate. Object-level checks run in DRF permission classes (`IsEstimateOwnerOrAdmin`, `CanViewEstimate`).

---

## 4. Estimates

### 4.1 Create an estimate

`POST /api/v1/estimates` — role: analyst, admin · throttle: 30/hour/user

Request:

```json
{
  "question": "TAM for veterinary practice-management software in India and the US, 2026",
  "confidentiality": "internal",
  "template_id": null
}
```

| Field | Rules |
| --- | --- |
| question | Required, 10–2000 characters, plain text |
| confidentiality | Optional, `public` \| `internal` \| `confidential`, default `internal`. `confidential` routes all LLM calls to the local model. |
| template_id | Optional UUID of an active industry template |

Response `202 Accepted`, `Location: /api/v1/estimates/{id}`:

```json
{
  "id": "4c1d2f6e-…",
  "status": "queued",
  "events_url": "/api/v1/estimates/4c1d2f6e-…/events",
  "created_at": "2026-12-10T09:05:11Z"
}
```

### 4.2 `MarketSpec` (produced by parsing; editable before confirmation)

```json
{
  "product": "Veterinary practice-management software (cloud subscription)",
  "buyer_type": "b2b",
  "buyer_description": "Veterinary clinics and hospitals",
  "geographies": ["IN", "US"],
  "target_year": 2026,
  "currency": "USD",
  "value_basis": "annual_revenue",
  "sam_segments": [
    { "dimension": "size_class", "values": ["1-4", "5-9", "10-19"] }
  ],
  "som": { "horizon_years": 3 }
}
```

Validation: `buyer_type` ∈ `b2b`, `b2c`, `b2g`; `geographies` 1–20 valid codes; `target_year` 2000–2100; `currency` ISO 4217; `value_basis` ∈ `annual_revenue`, `annual_units`.

### 4.3 List estimates

`GET /api/v1/estimates?status=completed&mine=true&q=veterinary&cursor=…`

Response `200` (list envelope), each item:

```json
{
  "id": "4c1d…",
  "question": "TAM for veterinary practice-management software…",
  "status": "completed",
  "confidentiality": "internal",
  "current_revision": 3,
  "headline": { "measure": "TAM", "base": "412000000.000000", "currency": "USD", "grade": "B" },
  "created_by": { "id": "1b5c…", "display_name": "Prateek" },
  "created_at": "2026-12-10T09:05:11Z",
  "completed_at": "2026-12-10T09:08:40Z"
}
```

### 4.4 Get an estimate

`GET /api/v1/estimates/{id}` → `200`

```json
{
  "id": "4c1d…",
  "question": "…",
  "spec": { "...": "MarketSpec" },
  "status": "completed",
  "confidentiality": "internal",
  "current_revision": 3,
  "error_code": null,
  "retry_count": 0,
  "max_retries": 3,
  "steps": [
    { "step": "fetch_official", "status": "succeeded", "started_at": "…", "finished_at": "…", "detail": { "sources": ["census_cbp", "bea", "mospi"], "facts": 42 } }
  ],
  "results": [
    {
      "measure": "TAM",
      "range": { "low": "318000000.000000", "base": "412000000.000000", "high": "530000000.000000" },
      "currency": "USD",
      "grade": "B",
      "divergence_flag": false,
      "divergence_driver": null
    },
    { "measure": "SAM", "range": { "...": "…" }, "currency": "USD", "grade": "B" },
    { "measure": "SOM", "range": { "...": "…" }, "currency": "USD", "grade": "C", "horizon_years": 3 }
  ],
  "narrative": {
    "html": "<p>The US and India market is <span data-ref=\"result:TAM.base\">USD 412M</span>…</p>",
    "stale": false
  },
  "published_comparisons": [
    {
      "fact_id": "9a0e…",
      "publisher": "Example Consulting",
      "title": "Animal health market outlook",
      "value": "450000000.000000",
      "currency": "USD",
      "tier": "D",
      "scope_match": "partial"
    }
  ]
}
```

`narrative.html` is server-rendered from the validated template; every number is wrapped in an element with `data-ref` so the UI can open its source. The HTML is sanitised server-side (allow-list of tags) and rendered by the client without `dangerouslySetInnerHTML` on unsanitised content.

`GET /api/v1/estimates/{id}/summary` → compact form for the Excel add-in: `id`, `status`, `results` only.

### 4.5 Progress stream (Server-Sent Events)

`GET /api/v1/estimates/{id}/events` — `Accept: text/event-stream` · same auth as other endpoints · supports `Last-Event-ID` for resume.

```
id: 17
event: step_completed
data: {"step":"fetch_official","status":"succeeded","detail":{"facts":42}}

id: 18
event: codes_proposed
data: {"mappings_url":"/api/v1/estimates/4c1d…/code-mappings"}
```

Event types: `status_changed`, `step_started`, `step_completed`, `step_failed`, `codes_proposed`, `results_ready`, `narrative_ready`, `completed`, `failed`, `retried`, `heartbeat` (every 15 s). Stream closes after `completed`, `failed` or `cancelled`.

`retried` (`{"attempt": 1, "previous_error_code": "dependency_unavailable"}`) is stored when a failed estimate is retried (§4.7a), followed by a `status_changed`. The stream that carried the `failed` event has already closed, so the client opens a new one. A stream that replays history (no `Last-Event-ID`, or an id before the failure) passes the old `failed` event and goes on with the retry's events; it closes only at a `failed` that no `retried` follows.

### 4.6 Code mappings

`GET /api/v1/estimates/{id}/code-mappings` → `200`

```json
{
  "results": [
    {
      "id": "3f6a9c2e-…",
      "geography": "US",
      "system": "naics_2022",
      "code": "541940",
      "title": "Veterinary Services",
      "confidence": "0.910",
      "is_niche": true,
      "confirmed": false
    }
  ]
}
```

`POST /api/v1/estimates/{id}/code-mappings/confirm` — owner or admin · status must be `awaiting_confirmation`

```json
{
  "mappings": [
    { "geography": "US", "system": "naics_2022", "code": "541940", "is_niche": true },
    { "geography": "IN", "system": "nic_2008", "code": "75000", "is_niche": true }
  ],
  "spec_overrides": { "target_year": 2026 }
}
```

Response `202` with the estimate status `running`. Codes are validated against `taxonomy_industrycode`; unknown codes → `400`.

### 4.7 Cancel

`POST /api/v1/estimates/{id}/cancel` → `202`. Allowed from `queued`, `parsing`, `awaiting_confirmation`, `running`; otherwise `409 invalid_state`.

### 4.7a Retry

`POST /api/v1/estimates/{id}/retry` — role: analyst (creator) or admin · `Idempotency-Key` header optional (UUID) · throttle: shares the create-estimate limit (30/hour/user) · no body

Starts the run again for an estimate whose status is `failed`. Response `202 Accepted`, same body as create (`id`, `status`, `events_url`, `created_at`), with `status` set to where the run resumes: `queued` (it failed while parsing the question), `parsing` (while proposing codes) or `running` (after the codes were confirmed). A repeat with the same `Idempotency-Key` within 24 hours returns the first response and starts nothing. The estimate's `error_code` is cleared; the previous one is kept in the `retried` event and the audit record.

| Status | `code` | When |
| --- | --- | --- |
| 403 | `permission_denied` | Viewer, or an analyst who is not the creator, on an estimate they can see |
| 404 | `not_found` | The estimate does not exist or is not visible to the caller (another user's `confidential` estimate) |
| 409 | `invalid_state` | The estimate is not `failed` (this includes a double click: the first call made it `queued`) |
| 409 | `retry_limit_reached` | Already retried `MAX_ESTIMATE_RETRIES` times (default 3); create a new estimate |
| 429 | `rate_limited` | Throttle exceeded, or the creator already has `MAX_ACTIVE_ESTIMATES_PER_USER` estimates in progress |

Behaviour:

- **Resume, not restart.** The worker continues from the last LangGraph checkpoint taken before the step that failed; earlier steps are not repeated. Ledger facts are keyed by a natural key, so a repeated step does not create duplicate facts, and the other steps rewrite their own rows (the same property crash-resume relies on). If there is no usable checkpoint, the worker drops the thread and starts the graph from the beginning; facts already stored are reused.
- **Same estimate.** Question, spec, confirmed codes, confidentiality and owner are unchanged, so a `confidential` estimate still uses only the local model. The estimate id, its steps (each attempt keeps its own row) and its events stay; the id is not replaced.
- **Audit.** `estimate.retried` with the actor, the estimate id and `{"attempt": n, "previous_error_code": "…"}`.
- **Progress.** A `retried` and a `status_changed` event are stored before the response returns, so clients that reconnect with `Last-Event-ID` see the restart.

### 4.8 Method tree

`GET /api/v1/estimates/{id}/method-tree?revision=3` → `200`

```json
{
  "revision": 3,
  "measures": [
    {
      "measure": "TAM",
      "methods": [
        {
          "method": "bottom_up",
          "formula_id": "bottom_up.v1",
          "status": "succeeded",
          "range": { "low": "…", "base": "…", "high": "…" },
          "weight": "0.45000",
          "grade": "B",
          "root": {
            "node_id": "c7a1…",
            "label": "Bottom-up TAM, US",
            "expression": "eligible_clinics × annual_spend",
            "range": { "low": "…", "base": "…", "high": "…" },
            "inputs": [
              { "role": "count", "kind": "fact", "id": "f3b2…", "label": "Establishments, NAICS 541940, 2023", "value": "34512.000000", "tier": "A" },
              { "role": "share", "kind": "assumption", "id": "a9d0…", "label": "Cloud adoption share", "range": { "low": "25", "base": "35", "high": "50" }, "version": 2 },
              { "role": "price", "kind": "node", "id": "d1e4…", "label": "Annual spend per clinic" }
            ]
          }
        }
      ]
    }
  ]
}
```

Nested `node` inputs are expanded to a depth of 6; deeper nodes return `"truncated": true` with their `id` for a follow-up call (`GET /estimates/{id}/calc-nodes/{node_id}`).

### 4.9 Assumptions

`GET /api/v1/estimates/{id}/assumptions` → list of:

```json
{
  "id": "a9d0…",
  "key": "adoption_rate",
  "label": "Share of clinics that could adopt cloud software",
  "unit": "percent",
  "range": { "low": "25.000000", "base": "35.000000", "high": "50.000000" },
  "rationale": "Vendor survey reports 31% current cloud use; range widened for 2026.",
  "origin": "agent",
  "version": 2,
  "supporting_fact_ids": ["e11c…"]
}
```

`PATCH /api/v1/estimates/{id}/assumptions/{assumption_id}` — owner or admin · `If-Match: "2"` required · throttle 300/hour/user

```json
{
  "range": { "low": "20", "base": "30", "high": "45" },
  "rationale": "Our India sales team reports lower cloud readiness."
}
```

Rules: low ≤ base ≤ high; percent within 0–100; rationale 10–2000 characters. Response `200` returns the updated assumption (new `version`, `ETag`) and the new `revision` with all `results`. The calculation runs synchronously; the narrative is regenerated in the background (`stale: true` until done).

### 4.10 SAM and SOM settings

`PUT /api/v1/estimates/{id}/sam-segments` — owner or admin

```json
{
  "segments": [
    { "dimension": "geography", "values": ["US-CA", "US-TX", "IN-MH"] },
    { "dimension": "size_class", "values": ["1-4", "5-9"] }
  ]
}
```

`PUT /api/v1/estimates/{id}/som-settings`

```json
{
  "horizon_years": 3,
  "share": { "low": "1", "base": "3", "high": "6" },
  "conversion_rate": { "low": "5", "base": "10", "high": "15" },
  "revenue_per_customer": { "low": "900", "base": "1200", "high": "1500", "currency": "USD" }
}
```

Both return `200` with the new revision's results. `dimension` ∈ `geography`, `size_class`, `industry_code`, `channel`, `custom`.

---

## 5. Facts and sources

### 5.1 Get a fact

`GET /api/v1/facts/{id}` — visible if the caller can view any estimate that uses it, or the fact is from a public source

```json
{
  "id": "f3b2…",
  "label": "Establishments, NAICS 541940",
  "value": "34512.000000",
  "unit": "count",
  "currency": null,
  "period": { "label": "2023", "start": "2023-01-01", "end": "2023-12-31" },
  "geography": "US",
  "industry_code": { "system": "naics_2022", "code": "541940", "title": "Veterinary Services" },
  "tier": "A",
  "source": {
    "slug": "census_cbp",
    "name": "County Business Patterns",
    "publisher": "U.S. Census Bureau",
    "licence_name": "Public domain (U.S. Government work)",
    "attribution_text": ""
  },
  "dataset": { "external_id": "cbp/2023", "title": "County Business Patterns 2023" },
  "series_id": "ESTAB",
  "source_url": "https://www.census.gov/programs-surveys/cbp/data/api.html",
  "extraction": { "method": "api_field", "path": "/1/2", "quote": null, "page_ref": null },
  "release_date": "2025-06-26",
  "retrieved_at": "2026-12-10T09:06:02Z",
  "snapshot": { "id": "5e9f…", "content_sha256": "b4c1…", "retrieved_at": "2026-12-10T09:06:02Z" },
  "report": null,
  "citation": { "text": "U.S. Census Bureau. County Business Patterns 2023. Establishments, 2017 NAICS 541940, 2023. Available at https://api.census.gov/data/2023/cbp (accessed 2026-12-10). This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau. Licence: U.S. Government work; terms at …", "url": "https://api.census.gov/data/2023/cbp" },
  "status": "active"
}
```

The example values above are illustrative.

`GET /api/v1/facts/{id}/snapshot` — analyst, admin · returns `302` to a short-lived (5 minute) signed URL for the raw response.

### 5.2 Published figures (large-firm reports)

`POST /api/v1/published-figures` — analyst, admin · throttle 60/hour/user

```json
{
  "report": {
    "publisher": "McKinsey & Company",
    "title": "Report title as published",
    "publication_date": "2025-09-15",
    "url": "https://www.example.com/report",
    "method_disclosed": false,
    "method_notes": ""
  },
  "figure": {
    "label": "Global veterinary software market size",
    "value": "1800000000",
    "unit": "money",
    "currency": "USD",
    "period_label": "2025",
    "geography": "WLD",
    "quote": "The global veterinary software market reached $1.8 billion in 2025.",
    "page_ref": "p. 12"
  }
}
```

Validation: URL must be `https` and pass the safe-fetch allow rules; `quote` required and must contain the value (after normalising units such as "billion"); tier is set by the server (`C` if `method_disclosed`, else `D`). Response `201` with the created fact.

`GET /api/v1/published-figures?publisher=…&q=…` → list of facts with their report.

### 5.3 Sources

`GET /api/v1/sources` — any role

```json
{
  "results": [
    {
      "slug": "bea",
      "name": "BEA Data API",
      "publisher": "U.S. Bureau of Economic Analysis",
      "default_tier": "A",
      "enabled": true,
      "health": "ok",
      "last_health_check_at": "2026-12-10T06:00:00Z",
      "licence_name": "Public domain (U.S. Government work)"
    }
  ]
}
```

`PATCH /api/v1/sources/{slug}` — admin · body `{ "enabled": false }` · audited. API keys are never readable or writable through the API.

---

## 6. Taxonomy

`GET /api/v1/taxonomy/codes/search?q=drone%20crop%20spraying&system=naics_2022&limit=10` → ranked codes:

```json
{
  "results": [
    { "system": "naics_2022", "code": "115112", "title": "Soil Preparation, Planting, and Cultivating", "level": 6, "score": "0.812" }
  ]
}
```

`GET /api/v1/taxonomy/codes/{system}/{code}` → code with parent, children and concordances.

---

## 7. Exports

`POST /api/v1/estimates/{id}/exports` — any role that can view the estimate · throttle 20/hour/user

```json
{ "format": "xlsx", "revision": 3 }
```

Response `202`: `{ "id": "e0f1…", "status": "queued" }`

`GET /api/v1/exports/{id}` → `{ "id", "status", "format", "download_url", "expires_at" }`. `download_url` is present only when `status` = `ready`; it is a signed URL valid for 5 minutes. Downloading is recorded in the audit log.

---

## 8. Templates

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET | `/templates` | any | List active templates |
| POST | `/templates` | admin | Create from an estimate: `{ "name", "description", "source_estimate_id" }` |
| PATCH | `/templates/{id}` | admin | Rename, deactivate |

---

## 9. Admin and operations

Paths below are under `/api/v1`, except the two health checks, which are served at the site root (`/health/live`, `/health/ready`) so load balancers can probe them without API routing.

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET | `/audit-events?object_type=estimate&object_id=…` | admin | Audit trail |
| GET, POST | `/users`, `/users/{id}` (PATCH) | admin | User management, §9.1 |
| GET | `/evaluation/runs?case=…` | admin | Benchmark results |
| GET | `/health/live` | none | `200 {"status":"ok"}`, no details |
| GET | `/health/ready` | none | `200` or `503`, no component details exposed publicly; full detail only in logs |

### 9.1 Users (admin only)

There is no self-registration (AD-13). An admin manages accounts in the web app (Admin → Users).

`User` = `{ id, email, display_name, role: "viewer"|"analyst"|"admin", is_active, last_login, created_at }`

| Method | Path | Body / query | Result |
| --- | --- | --- | --- |
| GET | `/users` | `q` (email or name), `role`, `active=true\|false`, `cursor`, `page_size` | List envelope, ordered by email |
| POST | `/users` | `email`, `display_name`, `role`, `password` (the admin sets the initial password; no email is sent) | `201 User`. `400` with `details.password` if the password fails the validators (§2), `409 duplicate` if the email exists (ignoring case) |
| PATCH | `/users/{id}` | any of `display_name`, `role`, `is_active` | `200 User` |

Rules: an admin cannot deactivate or demote their own account, and the last active admin cannot be deactivated or demoted (`409 invalid_state`). Deactivating blacklists all of the user's refresh tokens (web and add-in) and an access token stops working on its next request, so the person is signed out at once; their estimates stay. A superuser keeps the admin role. Audited as `user.created`, `user.role_changed` (`from`, `to`), `user.updated`, `user.deactivated` and `user.activated`; the password is never logged. There is no password-reset endpoint yet: use `create_local_user` (without `--keep-password`) to set a new one.

---

## 10. Throttles (per user unless noted)

| Scope | Limit |
| --- | --- |
| Create estimate (shared with retry) | 30 / hour |
| Assumption and SAM/SOM edits | 300 / hour |
| Published figures | 60 / hour |
| Exports | 20 / hour |
| All other authenticated requests | 1,200 / hour |
| Auth endpoints (per IP) | 30 / minute |

Values are starting points, stored in settings, adjustable without code changes.

---

## 11. MCP tools (stretch)

Served by the MCP server, calling the same service layer with the caller's identity and permissions.

| Tool | Input | Output |
| --- | --- | --- |
| `estimate_tam` | `question` (string), `confidentiality` (optional) | `estimate_id`, status; the tool polls until completed or 10 minutes, then returns results |
| `get_estimate` | `estimate_id` | Results, grades, top sources (as in §4.4 without HTML) |
| `get_fact` | `fact_id` | Fact provenance (as in §5.1) |
| `list_sources` | none | Sources and health |

MCP tools never confirm code mappings automatically: if an estimate reaches `awaiting_confirmation`, the tool returns the proposed codes and a link to confirm them in the web app.

---

## 12. Excel add-in functions

| Function | Arguments | Returns |
| --- | --- | --- |
| `TAM.ESTIMATE(question, [geography], [year])` | text, ISO code, year | Base TAM (number); cell note links to the estimate |
| `TAM.RANGE(estimate_id, [measure])` | UUID, `TAM`/`SAM`/`SOM` | Spilled array: low, base, high |
| `TAM.SOURCE(estimate_id)` | UUID | Spilled table of top sources: label, value, tier, URL |

Custom functions call `POST /estimates` and `GET /estimates/{id}/summary`; code confirmation happens in the task pane. All calls use the add-in bearer token (§2.2).

`GET /api/v1/estimates/{id}/sources?limit=10` — any role that can view the estimate (hidden → `404`), used by `TAM.SOURCE`. Returns the facts used by the current revision's calc inputs, ordered by tier (A first), then by how many calc nodes use them (most first), then label. `limit` defaults to 10; values above 50 are treated as 50; a non-integer or a value below 1 returns `400`.

```json
{
  "results": [
    {
      "fact_id": "3f1a…",
      "label": "Veterinary establishments",
      "value": "34512",
      "unit": "count",
      "currency": null,
      "period": "2023",
      "geography": "US",
      "tier": "A",
      "source_name": "US Census Bureau County Business Patterns",
      "source_url": "https://api.census.gov/data/2023/cbp?…"
    }
  ]
}
```

---

## 13. Versioning and change policy

- Breaking changes go to `/api/v2`; `/api/v1` stays for at least 6 months after `/api/v2` ships.
- Additive fields may be added to responses at any time; clients must ignore unknown fields.
- The OpenAPI schema is generated with drf-spectacular at `/api/v1/schema/` (admin only in production) and the TypeScript client types are generated from it.
