# AD-13: Local email + password sign-in before Entra ID

Status: Accepted · 10 Dec 2026

## Context

The plan says the web app signs in through Microsoft Entra ID with OIDC (`architecture.md` §6,
`security.md` §4.1, `api_contracts.md` §2). The Entra app registrations are still to confirm
(`build_plan.md` Phase 0), and Phase 1 needs working sign-in, roles and permission checks so the
rest of the API can be built and tested against real users.

## Decision

The web app uses local email + password sign-in for now. Entra ID is added later.

- Endpoints under `/api/v1/auth/`: `GET csrf`, `POST login`, `POST refresh`, `POST logout`,
  `GET me` (`api_contracts.md` §2.1).
- `POST /auth/login` takes `{"email", "password"}`, requires the `X-CSRFToken` header (login
  CSRF), and returns the same body as `GET /auth/me`.
- After sign-in the backend issues the same JWT cookies the Entra design planned
  (`tam_access` 10 minutes, `tam_refresh` 8 hours, rotated, old token blacklisted), so the
  frontend and every other endpoint stay the same when Entra arrives.
- Passwords are hashed with Django's default hasher (PBKDF2-SHA256). Validators: minimum length
  12, not similar to the email or name, not a common password, not all digits.
- A failed sign-in (unknown email, wrong password or inactive user) returns `401` with one
  generic message and is audited as `auth.login_failed`. The auth endpoints are throttled at
  30/minute per client IP.
- There is no self-registration. An admin creates, deactivates and changes the role of users in
  the web app (Admin → Users, `api_contracts.md` §9.1), or creates or updates them with
  `python manage.py create_local_user --email ... --name ... --role viewer|analyst|admin`. The
  password is read from a prompt, or from `TAMSQUARE_NEW_USER_PASSWORD` for scripts, never from
  the command line.
- The `User` model keeps the nullable `entra_object_id` column, filled on first SSO sign-in
  once Entra is added.

## Alternatives

| Option | Why not |
| --- | --- |
| Wait for the Entra app registration | Blocks Phase 1 on an outside dependency with no date |
| Development-only fake login (no password) | Not usable for a pilot, and a bypass risks reaching a real environment |
| Django session login (admin-style) | Different session model from the planned JWT cookies; would be thrown away with Entra |
| Run a local OIDC provider (for example Keycloak) | Another service to run and secure for a temporary need |

## Consequences

- The refresh cookie path is `/api/v1/auth/`, not `/api/v1/auth/refresh` as first planned, so
  that `POST /auth/logout` can read and blacklist the refresh token. The cookie stays
  `HttpOnly`, `SameSite=Strict` and is sent to auth endpoints only.
- Entra ID is still the target. It will be added as extra endpoints (for example
  `GET /auth/login/entra` and `GET /auth/callback`) that issue the same cookies. Local sign-in
  is then switchable off per environment.
- There is no MFA until Entra is added. Do not expose the app outside the company network until
  then.
- Bearer tokens for the Excel add-in and MCP (`security.md` §4.3) depend on Entra and are not
  available yet.
- There is no self-service password reset. An admin sets a new password by running
  `create_local_user` again for the same email; removing access means setting the user inactive.
