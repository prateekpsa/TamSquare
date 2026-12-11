# Build Plan — TamSquare

Status: Draft for approval · Version 0.3 · 11 Dec 2026

Seven phases, built in order, each ending with a gate that must pass before the next phase starts. There is no fixed challenge deadline, so durations are working estimates for one or two developers and favour depth over speed.

Related documents: `architecture.md`, `database_schema.md`, `api_contracts.md`, `security.md`, `file_structure.md`.

---

## Overview

| Phase | Name | Estimate | Gate | Status (11 Dec 2026) |
| --- | --- | --- | --- | --- |
| 0 | Confirm and document | Week 1 | Architecture, schema, contracts, security and plan approved | ✅ Built; document approval and problem-statement mapping open |
| 1 | Core foundations | Weeks 2–3 | Ledger, calculator, taxonomy and the first six sources' connectors pass tests | ✅ Done; gate passed; remaining gaps closed 11 Dec 2026 (open items listed under Phase 1) |
| 2 | Agent and evidence | Weeks 3–4 | End-to-end estimate runs from the command line with full lineage | ✅ Done with one accepted exception (India clinic software refuses for lack of official data, 11 Dec 2026); 9 of 10 questions complete, lineage 100%, no tier D central value. Accuracy of the numbers is not part of the gate and is still weak (see Phase 2 open items) |
| 2b | Accuracy | After Phase 2 | Benchmark scores reviewed cases; targets set after the baseline run (see `accuracy_plan.md` §6) | 🟡 Stage 1 built (11 Dec 2026), exit check not met: benchmark command, unit-scale and per-household checks, down-weighting of unanchored priors and search/API caching are in; no baseline run yet and no case is reviewed. Plan and status: `accuracy_plan.md` §9, decision AD-15 (proposed) |
| 3 | Web chat app | Weeks 4–5 | Analyst completes an estimate in the browser, including assumption edits and Excel export | 🟡 Built and unit-tested (citations now in fact drawer and PDF); browser walkthrough against the real backend, PDF render (GTK) and generated API types pending |
| 4 | Excel add-in | Week 6 | `TAM.ESTIMATE` works in Excel desktop and web with sources pane | 🟡 Built, unit-tested (114 tests) and sideloaded in Excel desktop (11 Dec 2026): `TAM.ESTIMATE`, `TAM.RANGE`, `TAM.SOURCE`, code confirmation and sources pane work with local sign-in (AD-14). Excel on the web, the rest of the manual script, a colleague's traceability check and Entra SSO pending |
| 5 | Test, secure, demo | Weeks 6–7 | Security checklist, evaluation set, demo script all pass | 🟡 Documents drafted (runbook, demo script, checklist status, 13 benchmark cases); nothing run end to end |
| S | MCP server (stretch) | Week 7+ | Tools callable from one MCP client with correct permissions | ⬜ Not started |

Legend: ✅ done · 🟡 partly done · ⬜ not started.

Phases 1–2 and 3–4 overlap by design: frontend work starts once API contracts are stable.

---

## Phase 0 — Confirm and document (week 1)

**Goal:** agree what is being built before any business code.

Tasks:

1. Review and approve: `architecture.md`, `database_schema.md`, `api_contracts.md`, `security.md`, `file_structure.md`, this plan. Write `README.md`.
2. Map the challenge problem statement's requirements and judging criteria onto the plan; record any gaps.
3. Environment decisions:
   - **Decided:** repository and project name `TamSquare` (GitHub).
   - **Decided:** local PostgreSQL 16 + pgvector runs in Docker (`pgvector/pgvector:pg16`), with Redis and SearXNG in the same `infra/docker-compose.dev.yml`.
   - **Decided:** Ollama runs natively on the developer machine (installed). `nomic-embed-text` for code embeddings; `llama3.1:8b` for `confidential` estimates and extraction (pulled; slow on this machine, accepted).
   - **Decided:** Postgres on host port 5433 (5432 is used by another local project).
   - **To confirm:** hosting beyond local (Azure assumed), Entra ID app registrations (web + add-in), Key Vault access, pgvector on the target Postgres server, where Ollama runs in staging and production.
   - **To confirm:** data retention periods (`security.md` §10).
4. Register free API keys: Census, BEA, BLS, UN Comtrade, data.gov.in, Companies House, Data Commons, OpenAlex, Adzuna, Tavily, Groq; set an SEC user-agent contact.
5. Check each source's licence and attribution text; fill the `data_source` seed file.
6. Draft the evaluation set: 30–50 industries across US, EU, UK and India with published reference ranges and links.
7. Create the repository skeleton in `TamSquare` (folders, `.gitignore`, `.env.example`, CI stubs, `infra/docker-compose.dev.yml`, `scripts/dev-setup.ps1`). Check that `docker compose up` starts Postgres with `CREATE EXTENSION vector` working, and that Ollama answers on `localhost:11434`. No business code.

Deliverables: approved documents, `README.md`, seed files for sources and benchmarks, repository skeleton.

Progress (10 Dec 2026):

| Task | Status |
| --- | --- |
| 1. Documents and `README.md` | README written; documents awaiting approval |
| 2. Map problem statement | Waiting for the problem statement |
| 3. Environment decisions | Local environment done and verified (Docker services, Ollama models, `scripts/dev-setup.ps1`); hosting, Entra and retention still to confirm |
| 4. Register API keys | Configured in `backend/.env` and tested: Census, BEA, BLS, UN Comtrade, Data Commons, OpenAlex, SEC EDGAR (user-agent contact). Not set yet (not needed for Phase 1): data.gov.in, Companies House, Adzuna, Tavily. Variable names in `backend/.env.example` |
| 5. Licences and `data_source` seed | Seed file `backend/data/sources/data_sources.json` drafted for 21 sources; each licence still to verify (`licence_verified: false`) |
| 6. Evaluation set | `backend/data/benchmarks/cases.csv` has 13 cases (US 3, UK 4, EU 3, India 3) with published reference figures and source URLs (11 Dec 2026). Each is a single published value, so low equals high; the tolerance is a factor of two around the value (decided 11 Dec 2026). Three rows rest on a press report of the source. No niche markets yet. Gaps and reasons: `docs/evaluation_set_notes.md`. Nothing reads `cases.csv` yet (`run_evaluation` reads `questions.csv`) |
| 7. Repository skeleton | ✅ Done: backend and frontend skeletons, CI workflows, pre-commit config (apps and migrations followed in Phase 1) |

**Gate:** written approval of the documents; open questions closed or explicitly deferred.

---

## Phase 1 — Core foundations (weeks 2–3)

**Goal:** the data model, the calculator and the first connectors, fully tested.

Backend tasks:

1. Django project, settings split, custom user model, structlog, error envelope, cursor pagination, health endpoints.
2. Local email + password sign-in (AD-13; Entra OIDC later), JWT cookies, refresh rotation, CSRF, `/auth/me`, roles; permission classes.
3. Models and migrations for `accounts`, `taxonomy`, `sources`, `ledger`, `estimates`, `audit`, `exports` (schema as in `database_schema.md`, including all CHECK constraints and indexes).
4. Taxonomy loader for NAICS 2022, NACE, NIC 2008, ISIC, HS 2022, UK SIC with concordances; embedding job (Ollama `nomic-embed-text`, 768-d) and pgvector search.
5. Outbound HTTP client with host allow-list, retries, redaction; Redis token-bucket rate limiter.
6. Snapshot storage with SHA-256 and key redaction.
7. Connectors: Data Commons, Census (CBP, Economic Census, Nonemployer), BEA, World Bank, MoSPI, SEC EDGAR. Each with discover/fetch/normalise/cite and VCR.py cassettes.
8. Calculation engine: formula registry, `bottom_up.v1`, `top_down.v1`, `supply_side.v1`, `trade_flow.v1`, `published.v1`, SAM and SOM formulas, range propagation, triangulation, grading, unit and currency normalisation.
9. Audit service and append-only database role.

Tests:

- Model constraint tests (each CHECK and UNIQUE rejects bad data).
- Formula tests including property-based tests (ranges stay ordered; scaling inputs scales outputs).
- Connector tests against cassettes; redaction tests (no key in snapshot URL or logs).
- Permission matrix skeleton for auth endpoints.

**Gate:** CI green; a script builds a bottom-up and a top-down US TAM for one industry from real cached data, and every number traces to a fact or assumption.

Status (11 Dec 2026):

Done:

- Local sign-in (email and password, JWT cookies, refresh rotation, CSRF) per AD-13, instead of Entra OIDC; `create_local_user` command.
- Roles (`viewer`, `analyst`, `admin`) and permission classes.
- Refresh-token reuse detection: a rotated or logged-out refresh token that is presented again revokes all of the user's refresh tokens (web and add-in) and is audited as `auth.refresh_reuse_detected`.
- Error envelope, request IDs, request body limit, security headers.
- Audit log, append-only in two layers: the runtime role `tamsquare_app` has only SELECT and INSERT on `audit_auditevent` (`infra/postgres/app_role.sql`, `manage.py setup_db_roles`, optional `DATABASE_OWNER_URL` for migrations), and a Postgres trigger blocks UPDATE and TRUNCATE for every role. The `prune_audit_events` command is the only way to delete (rows older than 730 days, as the owner).
- Outbound HTTP client with host allow-list and retries; Redis token-bucket rate limiting per source.
- Raw snapshot storage with redaction and SHA-256.
- Connectors: Census CBP, Economic Census, Nonemployer, BEA, World Bank, MoSPI ASI, SEC EDGAR, Data Commons — all with recorded VCR cassettes.
- Fact ledger with database CHECK constraints, idempotent recording and supersession; assumptions with versions and `412` on a version conflict.
- Taxonomy for 6 systems with pgvector search and keyword fallback (counts and sources in `backend/data/taxonomy/README.md`). Concordances: NAICS 2022↔ISIC 4, NIC 2008↔ISIC 4 (now including 1,301 national 5-digit sub-classes, 2,067 codes in all), NACE 2.1↔ISIC 4, UK SIC 2007↔ISIC 4 down to 5-digit codes, UK SIC 2007↔NACE 2.1, and HS 2022↔ISIC 4. The NACE, UK SIC and HS links are chained through published tables (no direct official files), so only one-to-one chains are marked exact and the rest are partial.
- Every connector's `cite()` builds a source-specific citation (with required attribution notices such as the Census and BEA ones) that reaches users through the fact API (`citation`), the Excel Sources sheet and PROV-JSON.
- Constraints: currency codes, SHA-256 hashes and the method-run range rule now have CHECK constraints; the redundant `fact_report_idx` is removed.
- Calculation engine: interval ranges, formula registry (all 13 formulas, including `fx.convert.v1`), triangulation, grading, lineage persistence and verification.

Gate result: `python manage.py build_demo_tam` builds a US TAM for veterinary practice-management software (NAICS 541940 buyers):

| Method | Calculation | Low / base / high |
| --- | --- | --- |
| Bottom-up | 34,296 establishments (CBP 2023) × 70 / 85 / 95% adoption × $2,400 / $4,800 / $9,600 a year | $57.6M / $139.9M / $312.8M |
| Top-down | $62.82B receipts (Economic Census 2022) × 0.15 / 0.30 / 0.50% software share | $94.2M / $188.5M / $314.1M |
| Triangulated | Grade A, spread 1.35× | $71.7M / $158.6M / $313.3M |

Lineage verified: 2 calc nodes, 2 facts, 3 assumptions. The three assumptions (adoption, spend per clinic, software share) are labelled demo placeholders; in Phase 2 they are replaced by cited agent estimates.

Checks: the gate command now has automated tests (`apps/estimates/tests/test_build_demo_tam.py`: seeded facts, recorded Census responses with no network, missing-fact and lineage-gap failures). The full backend suite on 11 Dec 2026: 856 passed, 6 skipped (local-service tests that need `TAMSQUARE_SERVICE_TESTS=1`, plus one duplicate matrix case); ruff, ruff format, mypy, bandit and `makemigrations --check` clean.

Tests status:

| Test item | Status |
| --- | --- |
| Model constraint tests | ✅ Every CHECK and UNIQUE in `database_schema.md` has a failing-row test (128 cases across accounts, taxonomy, sources, ledger, estimates, exports), including `ON DELETE PROTECT` on `calcinput.fact` |
| Formula property-based tests | ✅ Ranges, and all 13 registered formulas |
| Connector cassettes and redaction | ✅ All 8 connectors have cassettes (Census Nonemployer included); log-redaction tests in `core/tests/test_log_redaction.py`; snapshot saving tested directly |
| Permission matrix | ✅ Every `/api/v1` endpoint × role, including the add-in token endpoints and a successful sign-in per role |
| Audit role and retention | ✅ Role privileges, migration revoke, prune and dry-run, `ip_hash` CHECK |
| Taxonomy search and embeddings | ✅ pgvector ordering, keyword fallback, `embeddings.py`, `embed_codes`, new concordance builders |

Open items after the 11 Dec 2026 gap-closing pass:

- **Licences:** the project is for non-commercial research and information use (decision 11 Dec 2026), so the commercial-use restrictions of Adzuna, UN Comtrade and Eurostat do not apply and all three stay enabled. 16 of 21 sources have their terms checked against the publisher's page; the rest (OECD, data.gov.in, MoSPI, web search, published research) are unchecked because their pages are unreadable to automated fetches or publish no API terms, and nothing depends on it (`licence_verified` is a record, not a gate). What still holds: keep each source's attribution text with every figure, respect rate limits, and do not republish raw data. A commercial release would need to revisit this: Adzuna (paid licence), UN Comtrade (written UN permission), Eurostat (no commercial reuse of data on countries outside the EU, EFTA and candidate countries) and Tavily's terms (internal business purposes).
- **MoSPI NIC sub-class titles:** MoSPI allows free reproduction only after permission by e-mail, which has not been requested, so `backend/data/taxonomy/nic_2008/` is git-ignored (like `hs_2022/`) and rebuilt locally by `fetch_taxonomy` and `load_taxonomy`. Remove it from `.gitignore` if permission is granted.
- **NIC 60200** is missing from the official PDF and was not invented. HS↔ISIC and the NACE 2.1 links are chained and partial; no official weights exist.
- **CBP is NAICS 2017.** Census CBP 2021–2023 only offer NAICS 2017, so those facts are labelled `naics_2017` and have no industry-code link until a `naics_2017` system and 2017→2022 concordance are loaded (541940 is unchanged between vintages, so the demo is unaffected).
- **Entra sign-in** deferred per AD-13.
- **Production database roles:** the local database now runs on the app role (`DATABASE_URL`) with the owner in `DATABASE_OWNER_URL` (11 Dec 2026). In production, give `DATABASE_OWNER_URL` only to the migration and prune jobs; schedule `prune_audit_events` daily (no Celery beat schedule exists).
- **Refresh-reuse side effect:** two browser tabs refreshing at the same moment with the same cookie look like reuse and sign the user out everywhere. Add a short grace window if this shows up in Phase 3 testing. The cookie refresh path also has no row lock (the add-in path does).
- data.gov.in, Companies House, Adzuna and Tavily keys not set (not needed for Phase 1).
- Citations now reach the frontend fact drawer (with a copy button) and the PDF export, which uses the same `cite_fact()` path as the Excel Sources sheet (11 Dec 2026). The PDF's old source, licence and attribution columns are replaced by one citation string.

---

## Phase 2 — Agent and evidence (weeks 3–4)

**Goal:** a complete estimate from a plain-language question, with full lineage.

Tasks:

1. LLM gateway (LiteLLM) with confidentiality routing; Pydantic schemas for `MarketSpec`, extraction, assumption proposals; versioned prompts.
2. LangGraph graph with all nodes, PostgreSQL checkpointing, interrupt at `await_confirmation`, resume after confirmation.
3. Evidence pipeline: SearXNG + Tavily fallback, safe fetcher (all SSRF controls), Trafilatura extraction, value-in-quote and quote-in-page validation.
4. Published research handling: `published_report`, tier C/D by `method_disclosed`, scope matching, age rule (older than 3 years → tier D), reader for published large-firm reports.
5. Assumption proposals with ranges and rationale; niche share assumptions on code mappings.
6. SAM/SOM layer: segment filters, SOM settings, both routes, divergence flags.
7. Citation validator and narrative renderer (placeholders → sanitised HTML).
8. Remaining connectors: BLS, Eurostat, OECD, ILOSTAT (bulk via DuckDB + SDMX), UNdata, UN Comtrade, data.gov.in, Companies House, GLEIF, OpenAlex, Adzuna.
9. Estimate API endpoints and SSE events (`api_contracts.md` §4).

Tests:

- Graph tests with a fake LLM (deterministic outputs) covering success, insufficient data, cancellation and resume.
- SSRF suite; prompt-injection fixtures; citation-validator tests.
- Confidentiality routing test (confidential never reaches a hosted model).
- API tests for every estimate endpoint and the permission matrix.

**Gate:** 10 evaluation questions run end to end from the CLI; 100% of displayed numbers resolve to ledger records; no tier D value sets a central value.

Status (10 Dec 2026):

| Task | Status |
| --- | --- |
| 1. LLM gateway | ✅ LiteLLM with confidentiality routing (confidential → local Ollama only), versioned prompts, schema validation with one retry |
| 2. LangGraph graph | ✅ All 10 nodes, Postgres checkpointing, interrupt at code confirmation, resume; `run_estimate` and `run_evaluation` commands |
| 3. Evidence pipeline | ✅ SearXNG (+ Tavily fallback when keyed), safe fetcher with SSRF controls (honours `SSL_CERT_FILE` with verification on), Trafilatura and pypdf (text layer of the first 40 pages), value-in-quote and quote-in-page validation. Figures record the geography, currency and metric the page states; a worldwide or unspecified figure is not used as the target market |
| 4. Published research | ✅ `PublishedReport`, tier C/D by `method_disclosed`, 3-year age rule, scope matching |
| 5. Assumption proposals | ✅ Ranges and rationale; niche-share assumptions linked to code mappings. Prompt v3: the proposer never sees published market sizes (no circular shares); a number with no independent fact is marked "Unanchored prior", widened at least 3×, and capped at grade C; a method that only reproduces the published figure is dropped |
| 6. SAM/SOM layer | ✅ Segments, SOM settings, both routes, divergence flags; multi-geography sums and FX nodes |
| 7. Citation validator and narrative | ✅ Placeholders → sanitised HTML; template fallback |
| 8. Remaining connectors | ✅ All 11 (BLS, Eurostat, OECD, ILOSTAT, UNdata, UN Comtrade, data.gov.in, Companies House, GLEIF, OpenAlex, Adzuna) are written and registered in `registry.py` (19 connectors in all). Eurostat, OECD and ILOSTAT translate NACE Rev. 2.1 codes to Rev. 2 (996 Rev. 2 codes, 1,550 links). MoSPI queries 5-digit NIC codes at the 4-digit class and retries without the year when the latest release is older. data.gov.in works with its key (live check 11 Dec 2026: 451 mandi price facts); its only registered resource is mandi prices. Note: api.data.gov.in stalls requests that carry the default `python-httpx` user-agent; the app's own `TamSquare/0.1` is accepted. Cassettes are recorded for all except Adzuna, which is tested against hand-written response bodies until its key is set |
| 9. Estimate API and SSE | ✅ All `api_contracts.md` §4 endpoints, persisted SSE events with `Last-Event-ID` resume |

Tests: ✅ graph tests with a fake LLM (success, insufficient data, cancellation, resume, out-of-candidate codes); ✅ SSRF suite and prompt-injection fixtures; ✅ citation validator; ✅ confidentiality routing; ✅ API tests and permission matrix. Full backend suite on 11 Dec 2026: 1,019 passed, 6 skipped (local-service tests); ruff, ruff format, mypy, bandit and `makemigrations --check` clean.

Gate: ✅ passed with one accepted exception (11 Dec 2026). `python manage.py run_evaluation` on the 10 questions (hosted `gpt-5.4-nano` for internal questions): 9 of 10 completed, 108 of 108 displayed numbers resolve to ledger records (100%), and no tier D value set a central value.

**Accepted exception: `in_clinic_software` (India clinic management software, USD).** It ends in `insufficient_data` by design. The buyers are private clinics (NIC 8620), and India has no official count or revenue for them: MoSPI's ASI covers factories only (nothing for 8620, 5820 or 6201), ILOSTAT and UNdata return employment and national-accounts figures that cannot give a clinic count, and OECD was rate-limited. The only method left (published) rests on tier D web figures, and the gate forbids tier D evidence from setting a central value. We searched the data.gov.in catalogue (162,243 API datasets, 11 Dec 2026) and found no national private-clinic dataset: only government facilities, a Karnataka-only private hospital list, PM-JAY empanelled hospitals, and registered-doctor and AYUSH-practitioner counts (people, not clinics; a doctors-per-clinic assumption would be a guess). The decision is to keep the honest refusal instead of a made-up number. Revisit if an official private-clinic count is published (a bottom-up from ILOSTAT health employment ÷ assumed staff per clinic is possible but would be a low-grade guess).

Results of the last full run (base case; Copilot's independent figure in brackets, four of which are low-confidence guesses; comparison in `docs/evaluation_copilot_comparison.md`): vet software USD 574M (430M), dental imaging USD 1.63B (1.25B), restaurant POS USD 1.12B (1.6B), pet food USD 119B after a per-person fix (70B), India tractors INR 614B (870B), UK coffee GBP 13.9B (12.1B), UK accounting software GBP 51M (500M), Germany bicycles EUR 6.68B (6.3B), FR+ES solar installation EUR 13.8B (2.0B). Most are graded D with very wide ranges; accuracy is not a gate criterion.

Defects found by the evaluation and fixed (11 Dec 2026): wrong code selection (buyer and seller roles, principal-output gate); published figures taken from forecast years (growth-adjusted to the target year); NACE Rev. 2.1 codes queried as Rev. 2; MoSPI 5-digit codes and years beyond the latest release; supply-side added several layers of one value chain (now one stage per product); shares back-solved from the published figure (circular); published figures of unknown geography used as the target market; bottom-up per-household spend multiplied by a head count (the slot text now asks for per-person figures); grading too lenient for methods 100× apart.

Open items:

- Exchange rates come from the World Bank connector (series PA.NUS.FCRF) and are converted through traced `fx.convert.v1` nodes; a figure is dropped only when no rate is available for its currency.
- Local CPU model is slow (several minutes per LLM call); a hosted no-training model would speed up non-confidential runs.
- **Accuracy follow-ups (not gate items; now scheduled in Phase 2b, `docs/accuracy_plan.md`):** (1) a worldwide published figure is skipped, not scaled to the target country; scaling by the country's share of world GDP or consumption from ledger facts, as a traced node, would bring these figures back as tier C evidence and would help UK accounting, solar and pet food; (2) pet food still overshoots (the proposer sometimes applies a per-household spend to a head count, and top-down is an unanchored prior); a deterministic unit check is needed; (3) FR+ES solar has a 4.3B–42.8B range and is not yet diagnosed; (4) `gpt-5.4-nano` varies between runs on code choice, and a stronger model for code mapping only is an option; (5) summing every linked Rev. 2 NACE code can pull in catch-all channel codes; (6) triangulation does not yet down-weight methods built only on unanchored priors; (7) UK SIC to ISIC for OECD and ILOSTAT is still read as digits; (8) unusable-year published figures are skipped but not shown in the published-comparison display.
- The data.gov.in catalogue dump (`data_gov_in/apis_datasets.csv`, 209 MB) is git-ignored and can be regenerated; it is a reference, not source.

---

## Phase 2b — Accuracy (planned, 11 Dec 2026)

Goal: measure how close estimates are to known values, then improve them with measured inputs, better ranges and more methods. Full plan, workstreams and sources: `docs/accuracy_plan.md`. Range decision: `docs/adr/0015-monte-carlo-ranges-and-calibration.md` (AD-15, proposed).

| Stage | Workstreams | Exit check |
| --- | --- | --- |
| 1. Measure | Accuracy benchmark that reads `cases.csv`, quick fixes from the Phase 2 follow-ups, search and API caching | Baseline on at least 30 reviewed cases |
| 2. Honest ranges | Monte Carlo ranges, calibration, sensitivity view | P10–P90 coverage 70–90% by leave-one-out |
| 3. Better inputs | Census product lines, BLS Consumer Expenditure Survey, BEA input-output, AIES; company build-up method (EDGAR, Companies House, filings.xbrl.org, Wikidata) | Median absolute log10 error below the baseline |
| 4. More methods | Cross-country analog, scope of published figures, model ensemble | Each change kept only if the benchmark improves |

Gate (provisional, set after the baseline run): at least 60% of reviewed cases within a factor of two, median absolute log10 error of 0.3 or less, and P10–P90 coverage between 70% and 90%. A fifth of the cases stay held out from tuning.

Status (11 Dec 2026): Stage 1 code is built and tested (717 tests across the affected apps); worldwide-figure scaling is designed but not built, and the UK accounting code fix was skipped (details in `accuracy_plan.md` §9). Open: a named reviewer for benchmark rows, 27 drafted candidate cases to review (`cases_candidates.csv`), and the baseline run.

---

## Phase 3 — Web chat app (weeks 4–5)

**Goal:** analysts use the tool in the browser.

Tasks:

1. Vite + React + TypeScript + Tailwind project; generated API types; API client with cookies, CSRF and refresh-on-401.
2. Auth provider, protected routes with loading state, role-aware UI.
3. New estimate (question form with Zod validation, duplicate-submit protection), progress timeline over SSE with reconnect.
4. Code confirmation screen (search codes, mark niche, confirm).
5. Results: TAM/SAM/SOM cards with ranges and grades, range chart, published-figure comparison, divergence warnings.
6. Method tree and fact drawer (source, period, quote, tier, snapshot link, licence).
7. Assumption editor (If-Match versioning, conflict handling), SAM/SOM settings, instant recalculation.
8. Exports menu (xlsx, pdf, prov_json) with status polling; published-figure form; sources page; admin pages (templates, audit).
9. Exports backend: openpyxl workbook with Sources sheet, WeasyPrint PDF, lineage JSON.
10. Accessibility: keyboard navigation, focus management in dialogs and drawers, colour contrast.

Tests:

- Vitest + Testing Library for forms, protected routes, error and empty states.
- Playwright: sign-in (test identity provider in staging), create estimate, confirm codes, edit an assumption, export Excel, open a fact's source.

**Gate:** a new analyst completes a full estimate and export without help; Lighthouse accessibility score ≥ 90 on main pages.

Status (10 Dec 2026):

| Task | Status |
| --- | --- |
| 1. Project, API client | ✅ Cookie auth, CSRF, refresh-on-401, error envelope. API types hand-written, not generated: `npm run generate:api-types` exists and the schema step works (`spectacular --validate` exits 0), but the TypeScript step has not run (blocked by the corporate TLS proxy; try `NODE_OPTIONS=--use-system-ca`). Only 8 of 33 `/api/v1` operations declare a response body, so generated types would cover request bodies and about 5 response types until views get `@extend_schema(responses=...)` serializers |
| 2. Auth and protected routes | ✅ Local sign-in page, loading state, role-aware nav |
| 3. New estimate and progress | ✅ Zod form, duplicate-submit protection (Idempotency-Key), SSE timeline with reconnect and polling fallback |
| 4. Code confirmation | ✅ Search, niche flag, confirm; 400/409 handling |
| 5. Results | ✅ TAM/SAM/SOM cards, range chart, published comparison, divergence warnings |
| 6. Method tree and fact drawer | ✅ Fact drawer shows the citation and attribution notice (11 Dec 2026) |
| 7. Assumption editor, SAM/SOM settings | ✅ If-Match, 412 conflict dialog, instant recalculation |
| 8. Exports menu, published-figure form, sources, audit | ✅ (no templates admin page: templates not built). Admin → Users page added 11 Dec 2026: create users with an initial password, change role, deactivate and reactivate (`/api/v1/users`, `api_contracts.md` §9.1); not yet clicked through in a browser against the real backend. No password reset yet |
| 9. Exports backend | 🟡 Excel (with hyperlinked Sources sheet) and lineage JSON done; PDF now lists citations and its HTML is unit-tested, but a real render needs the GTK runtime for WeasyPrint (returns 503 until installed) |
| 10. Accessibility | ✅ axe: 0 violations on all pages and overlays; Lighthouse accessibility 1.00 on login, list, new estimate, detail and sources (run on the production build with a mocked API); keyboard pass automated (20 tests) |

Tests: ✅ Vitest 23 passing (forms, protected routes, API client, narrative sanitising, assumption conflicts); ✅ exports backend 6 passing; ✅ Playwright end-to-end (71 tests, API mocked in the browser): the six flows, axe, screenshots, contrast and keyboard. Not yet run against the real backend.

Gate: ⬜ not yet attempted (needs API, worker and web app run together in a browser).

UI reform (Dec 2026): the web app was rebuilt on the Preferred Square brand theme. All styling comes from one file, `frontend/src/theme/theme.css`, with a lint guard (`npm run lint:theme`) in CI; shell, component kit and every page were migrated, and the estimate detail page now has Overview, Calculation, Assumptions, Sources and Activity tabs. Plan and per-phase notes: `frontend/uiux_reform.md`. Accessibility audit (axe, Lighthouse) and Playwright flows are still to do (reform Phase 6).

---

## Phase 4 — Excel add-in (week 6)

**Goal:** the same estimates inside Excel.

Tasks:

1. Office Yeoman project with shared runtime; manifest with SSO (`WebApplicationInfo`) for the API app registration.
2. Custom functions `TAM.ESTIMATE`, `TAM.RANGE`, `TAM.SOURCE` calling the API with bearer tokens.
3. Task pane (React, shared UI components): sources behind the selected cell, code confirmation, link to the web app.
4. Backend: bearer validation, CORS for the add-in origin only, add-in specific CSP.
5. Sideload testing on Excel for the web and Excel desktop (Windows).

Tests: function unit tests with a mocked API; manual test script for desktop and web; auth expiry and offline handling.

**Gate:** a finance or strategy colleague builds a small sizing sheet with the functions and can trace each number.

Status (11 Dec 2026):

| Task | Status |
| --- | --- |
| 1. Project and manifest | ✅ Office.js project with a shared runtime (`addin/`). SSO is not used: the `WebApplicationInfo` block in `manifest.xml` is commented out, and the add-in signs in with email and password and bearer tokens (ADR 0014, AD-14) until Entra is available |
| 2. Custom functions | ✅ `TAM.ESTIMATE`, `TAM.RANGE`, `TAM.SOURCE` |
| 3. Task pane | ✅ React pane with sign-in, code confirmation, sources for the selected cell and a link to the web app. It does not reuse the web app's UI components yet |
| 4. Backend | ✅ Bearer validation (own audience and token types, cookie+bearer mix rejected, refresh rotation with reuse detection), CORS for the add-in origin only without credentials, `X-Request-ID` and `Retry-After` exposed. The page CSP is set by the add-in host (`addin/csp.js`, header set documented in `addin/README.md`); no production host exists yet |
| 5. Sideload testing | 🟡 Excel desktop (Windows) sideloaded on 11 Dec 2026 and the main path passed: sign-in, `TAM.ESTIMATE` (status, code confirmation, result), `TAM.RANGE` (low, base, high matching the pane), `TAM.SOURCE` (tier A rows with Census links), and the sources pane. Not yet run: Excel on the web, Refresh TAM cells and sign-out checks, token expiry, offline and rate-limit handling, SAM/SOM, and the full `addin/docs/manual-test-script.md` |

Tests: ✅ 114 Vitest tests with a mocked API (functions, session, the four pane components, CSP) and 19 backend tests for add-in auth and headers. The manual test script covers token expiry, offline and rate-limit handling but only its main path has been run.

Open items:

- The tightened CSP worked in the Excel desktop sideload (the pane loaded; its console showed no CSP violations). Excel on the web is untested and may block an HTTPS page calling the HTTP API.
- **Manifest permission:** `ReadWriteDocument` is required. With `ReadDocument` only, Excel desktop could not start the custom functions in the shared runtime (the function stayed `#BUSY`, Refresh failed with "insufficient permissions"). The add-in writes no cell contents. Documented in `security.md` §4.3, the manifest and the add-in README.
- Local dev note: the add-in's dev server needs port 3000; another project's container (`re-feasibility-studio`) was using it and had to be stopped, and the Office "WebView Stop On Load" debug dialog must be cancelled.
- Known gaps from the add-in README: no cell note linking to the estimate (needs ExcelApi 1.18), geography and year are appended to the question text, and `=TAM.RANGE(A1)`-style references are not traced in the pane.
- Minor auth gaps, accepted under AD-14: no `WWW-Authenticate` header on a bad bearer token, successful add-in refreshes are not audited, and there is no lockout beyond the 30 per minute per-IP throttle.
- Entra SSO is still to do (needs the app registration).
- On this machine the add-in tests pass from PowerShell but fail in Git Bash with `Vitest failed to find the runner`; the cause is unknown.

---

## Phase 5 — Test, secure, demo (weeks 6–7)

**Goal:** production-quality release for the challenge.

Tasks:

1. Run the full evaluation set; publish per-industry results (within range, log error, grade, method agreement); tune grading thresholds and weights.
2. Complete the security checklist (`security.md` §15); fix all high findings.
3. Load test: 10 concurrent estimates against free-tier limits; confirm throttles and source token buckets hold.
4. Deployment to staging and production (Azure templates in `infra/azure/`), migrations as a release step, backups verified.
5. Operational runbook: rotating keys, disabling a source, re-running a failed estimate, restoring from backup.
6. Demo script: 3 contrasting markets (a US B2B niche, an India market, an EU market), showing traceability, assumption edits and SAM/SOM.

**Gate:** evaluation report reviewed; security checklist complete; demo rehearsed twice end to end.

Status (11 Dec 2026):

| Task | Status |
| --- | --- |
| 1. Evaluation run | ⬜ Not run. 13 benchmark cases with published reference figures exist (`cases.csv`, `docs/evaluation_set_notes.md`); the tolerance is decided (the tool's base value must lie within a factor of two of the published value, `[value / 2, value x 2]`, with log10 error reported) but nothing reads `cases.csv` yet. The accuracy benchmark that reads it is workstream A of `docs/accuracy_plan.md` (Phase 2b) |
| 2. Security checklist | 🟡 `docs/security_checklist_status.md` marks every `security.md` §15 item with its evidence. High-severity gaps: no staging or production, so TLS, Key Vault and network controls are unverified; local password sign-in only, with no MFA and no per-account lockout |
| 3. Load test | ⬜ Not started |
| 4. Deployment | ⬜ Not started (Azure templates, staging and production do not exist) |
| 5. Runbook | 🟡 `docs/runbook.md` drafted; commands checked with `--help`, and a local backup and restore were run. Owner and Redis password rotation, the Task Scheduler example and a restore into a new server were not run |
| 6. Demo script | 🟡 `docs/demo_script.md` drafted for three markets with a cached fallback. UI steps come from reading the code, not from a walkthrough, and it is unknown which of the three questions finish with a good grade |

Open items:

- **Policy conflict: resolved 11 Dec 2026.** Confidential estimates may use the local model or the pinned OpenAI model (`security.md` §7.1); §15 item 8, `security_review.md`, `security_checklist_status.md` and `architecture.md` were reworded to match. Residual risk: with `OPENAI_API_KEY` set, confidential questions leave the machine.
- **Retry added 11 Dec 2026:** `POST /api/v1/estimates/{id}/retry` (creator or admin, at most 3 retries, audited) and a Retry button on failed estimates; tests pass against an in-memory checkpoint saver. Not yet exercised live against the Postgres checkpointer with real nodes.
- After an assumption edit the narrative is marked stale but never regenerated.
- `JWT_SIGNING_KEY` is required in production but missing from `backend/.env.example`, and `AUDIT_RETENTION_DAYS` is not defined in any settings file (the 730-day default applies).
- Medium gaps: no CI or update bot for the add-in, Redis TLS not enforced in production, and no test for the "no tool calls" claim.

---

## Stretch — MCP server (week 7+)

1. MCP server exposing `estimate_tam`, `get_estimate`, `get_fact`, `list_sources` over the service layer.
2. Entra OAuth for MCP clients; same permissions and confidentiality routing.
3. Test with one client (Copilot Studio agent or Claude).

**Gate:** tools return the same results as the API for the same user; code confirmation is never automated.

---

## Definition of done (every task)

- [ ] Code reviewed by a second person.
- [ ] Tests written and passing; coverage on `calc/`, `ledger/`, `evidence/validate.py` and permissions ≥ 90%.
- [ ] Migrations reviewed for production data impact.
- [ ] No secrets in code, logs or fixtures (gitleaks clean).
- [ ] API changes reflected in `api_contracts.md` and regenerated TypeScript types.
- [ ] Errors use the standard envelope; loading, empty and error states handled in the UI.
- [ ] Audit events recorded for state-changing actions.

## Working practices

- Branches: `main` (protected) ← feature branches; pull requests need CI green and one approval.
- Environments: local → staging → production; staging uses separate keys and database.
- Releases tagged; changelog kept in `README.md` until a separate file is needed.
- Weekly demo to the manager; plan adjusted at each phase gate.

## Risks to the plan

| Risk | Effect on plan | Response |
| --- | --- | --- |
| Docker Desktop issues on Windows (WSL 2 backend, disk space, corporate proxy) | Slower Phase 1 set-up | Keep data in named volumes; document the reset steps in `README.md`; Tavily instead of SearXNG if the SearXNG container is blocked |
| Free-tier limits change | Connector rework | Connectors are isolated; limits in config; cassettes keep tests running |
| Industry-code mapping weaker than expected | Lower accuracy on niche markets | More time for taxonomy tuning in Phase 2; templates for common markets |
| Local chat model too slow or too weak on this machine | Confidential estimates slow or less accurate | Use a smaller local model for extraction; paid no-training tier if approved |
| Office SSO set-up delays | Phase 4 slips | Start the Entra app registration in Phase 0 |
