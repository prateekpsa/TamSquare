# AD-14: Excel add-in signs in locally and uses short-lived bearer tokens until Entra Office SSO

Status: Accepted · 10 Dec 2026

## Context

The Excel add-in (Phase 4) was planned to use Office SSO: `OfficeRuntime.auth.getAccessToken`
returns an Entra token that the API validates (`security.md` §4.3). Entra is not available yet
(AD-13), and the web app's cookie sign-in does not suit the add-in: it runs on another origin
inside Office, where third-party cookies are unreliable and CORS with credentials would weaken
the API's CSRF model.

## Decision

The add-in signs in with the same local email + password and receives bearer tokens in the
response body.

- `POST /api/v1/auth/addin/token {email, password}` returns
  `{"access", "refresh", "expires_in": 600, "user"}`; `POST /api/v1/auth/addin/refresh {refresh}`
  rotates the refresh token and blacklists the used one (reuse is `401`). No cookies are set and
  CSRF does not apply. Same throttle (`auth`, per IP), generic `401` and audit events
  (`auth.login` / `auth.login_failed` with `{"client": "addin"}`) as the web sign-in.
- Same signing key and lifetimes as the cookie tokens (access 10 minutes, refresh 8 hours), but
  their own token types (`addin_access`, `addin_refresh`) and audience (`aud: tamsquare-addin`).
  A cookie token is never accepted as a bearer token, and an add-in token is never accepted as a
  cookie.
- `Authorization: Bearer <access>` works on every `/api/v1` endpoint and is exempt from CSRF. A
  request with both a bearer token and the `tam_access` cookie is rejected with `401`.
- The add-in keeps tokens in memory only (never `localStorage`, `sessionStorage` or Office
  settings), so the user signs in again when the task pane reloads.
- CORS is enabled for `/api/v1/` only, for the exact origins in `ADDIN_ALLOWED_ORIGINS`, with
  `GET`/`POST`/`PATCH`/`PUT`, the `Authorization`, `Content-Type` and `Idempotency-Key` headers,
  and no credentials.

## Alternatives

| Option | Why not |
| --- | --- |
| Wait for Entra Office SSO | Blocks Phase 4 on an outside dependency with no date |
| Reuse the cookie session (CORS with credentials) | Third-party cookies in Office are unreliable; credentialed CORS weakens CSRF protection |
| Long-lived personal API keys | Hard to revoke and rotate, easy to leak from a workbook or a shared machine |
| Accept the web app's access token as a bearer token | Blurs the cookie and bearer modes; a leaked cookie token would work from any origin |

## Consequences

- The add-in asks for a password inside Excel. There is still no MFA (AD-13), so the API stays
  inside the company network.
- Bearer tokens are readable by the add-in's JavaScript. The short access lifetime, in-memory
  storage, refresh rotation and the strict CORS list limit the damage of a leak.
- Replaced by Entra Office SSO: when Entra arrives, the API validates Entra tokens on the same
  `Authorization: Bearer` header, and `/auth/addin/*` becomes switchable off per environment and is
  then removed.
