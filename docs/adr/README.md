# Architecture decision records

The first nine decisions (AD-01 to AD-09) are recorded in `architecture.md` §9. New decisions get
their own file here: `NNNN-short-title.md`, using the sections Context, Decision, Alternatives,
Consequences. Never edit an accepted record; supersede it with a new one.

| ID | Decision | Date |
| --- | --- | --- |
| AD-10 | Local development runs Postgres 16 + pgvector, Redis and SearXNG in Docker (`infra/docker-compose.dev.yml`), Postgres on port 5433 | 10 Dec 2026 |
| AD-11 | Ollama runs natively on the developer machine: `llama3.1:8b` for chat and extraction, `nomic-embed-text` (768-d) for code embeddings; slow responses are accepted | 10 Dec 2026 |
| AD-12 | Frontend uses the current Vite template: React 19, Vite 8, TypeScript 7, oxlint instead of ESLint | 10 Dec 2026 |
| AD-13 | Web sign-in is local email + password (admin-created users, same JWT cookies) until Microsoft Entra ID is added; refresh cookie path is `/api/v1/auth/` ([0013](0013-local-sign-in-before-entra.md)) | 10 Dec 2026 |
| AD-14 | Excel add-in signs in with local email + password and uses short-lived bearer tokens (`/auth/addin/*`, `aud: tamsquare-addin`, in memory only, CORS for `ADDIN_ALLOWED_ORIGINS`) until Entra Office SSO replaces them ([0014](0014-addin-local-bearer-tokens.md)) | 10 Dec 2026 |
| AD-15 | Proposed: show calibrated Monte Carlo P10–P90 as the estimate range, keep interval arithmetic as `bounds`, learn the calibration factor from the accuracy benchmark ([0015](0015-monte-carlo-ranges-and-calibration.md)) | 11 Dec 2026 |
