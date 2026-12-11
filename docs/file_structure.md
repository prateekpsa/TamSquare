# File Structure — TamSquare

Status: Draft for approval · Version 0.2 · 10 Dec 2026

One repository (monorepo), `TamSquare` on GitHub, with three deployable parts: `backend/` (Django API, workers, agent, MCP server), `frontend/` (web app) and `addin/` (Excel add-in). Shared docs live in `docs/`.

Why one repository: the API contracts, generated TypeScript types and tests change together; one pull request can update the backend and its clients consistently.

---

## 1. Top level

```
TamSquare/
├── README.md
├── docs/
│   ├── architecture.md
│   ├── database_schema.md
│   ├── api_contracts.md
│   ├── security.md
│   ├── file_structure.md
│   ├── build_plan.md
│   └── adr/                         # Architecture decision records (AD-01 … from architecture.md §9)
├── backend/
├── frontend/
├── addin/
├── infra/
│   ├── docker-compose.dev.yml       # Local dev: Postgres 16 + pgvector, Redis, SearXNG (127.0.0.1 only;
│   │                                #   Ollama runs natively on the host, not in Docker)
│   ├── postgres/init/01-extensions.sh   # Creates vector + citext (also in template1, for test DBs)
│   ├── searxng/settings.yml
│   └── azure/                       # Deployment templates (Bicep), added in Phase 5
├── scripts/
│   ├── dev-setup.ps1                # Windows: venv, npm install, .env copy, docker compose up,
│   │                                #   check Ollama is running and required models are pulled
│   ├── dev-setup.sh
│   └── generate-api-types.ps1       # OpenAPI schema → TypeScript types for frontend/ and addin/
├── .github/workflows/
│   ├── backend.yml                  # lint, type-check, tests, pip-audit, bandit
│   ├── frontend.yml                 # lint, type-check, tests, npm audit
│   └── security.yml                 # gitleaks, licence check
├── .gitignore
├── .gitattributes
├── .gitleaks.toml
├── .pre-commit-config.yaml          # gitleaks, ruff, private-key check
└── .editorconfig
```

---

## 2. Backend

The tree shows the target layout. Phase 1 files exist on disk; apps and files for later phases (for example `evidence/`, `agent/`, `exports/builders/`, `templates_app/`, `evaluation/`, `mcp_server/`, Entra `oidc.py` / `bearer.py`) are added when their phase starts.

```
backend/
├── manage.py
├── pyproject.toml                   # Dependencies (managed with uv), tool config (ruff, mypy, pytest)
├── uv.lock
├── .python-version                  # 3.12
├── .env.example                     # Variable names with dummy values only
├── conftest.py                      # Root pytest config; loads tests/fixtures.py for every test folder
├── config/
│   ├── __init__.py                  # Loads Celery app
│   ├── settings/
│   │   ├── base.py
│   │   ├── local.py
│   │   ├── staging.py
│   │   ├── production.py
│   │   └── test.py
│   ├── urls.py                      # /api/v1/ router, /health/live, /health/ready, admin (non-default path)
│   ├── asgi.py                      # ASGI app (needed for SSE)
│   ├── wsgi.py
│   └── celery.py                    # Celery app, queues: fetch, agent, exports
├── core/                            # Shared, no models of its own except abstract bases
│   ├── models.py                    # TimeStampedModel, UUIDModel, decimal/currency fields, shared choices, CHECK helpers
│   ├── roles.py                     # Role names (viewer, analyst, admin) and permission list per role; no DRF imports
│   ├── permissions.py               # DRF permission classes: role checks, CanViewEstimate, IsEstimateOwnerOrAdmin
│   ├── exceptions.py                # Error envelope, custom exception handler
│   ├── middleware.py                # Request ID, access log, body size limit, security headers
│   ├── request_context.py           # Per-request context (request ID) for logging, errors and audit
│   ├── parsers.py                   # JSON parser that never reads past the body limit
│   ├── pagination.py                # Cursor pagination
│   ├── throttles.py
│   ├── idempotency.py               # Idempotency-Key middleware/decorator
│   ├── logging.py                   # structlog JSON config, request context, secret redaction processor
│   ├── redaction.py                 # Strip secrets from URLs, headers, params and response bodies
│   ├── http.py                      # Outbound client for connectors: host allow-list, retries, rate limits, redaction
│   ├── ratelimit.py                 # Redis token buckets per source slug (per second and per day)
│   ├── storage.py                   # Object storage (local folder now, Azure Blob in Phase 5), signed download URLs
│   ├── decimal_utils.py             # NUMERIC(30, 6) helpers; values are strings in the API
│   ├── views.py                     # /health/live, /health/ready
│   └── tests/                       # API plumbing, outbound client and limits, redaction
├── apps/
│   ├── accounts/
│   │   ├── models.py                # User
│   │   ├── auth/
│   │   │   ├── authentication.py    # Cookie JWT authentication + CSRF check
│   │   │   ├── cookies.py           # JWT cookie set/clear/rotate
│   │   │   ├── oidc.py              # Planned (AD-13): Entra login/callback (PKCE, state, nonce)
│   │   │   └── bearer.py            # Planned (AD-13): Entra bearer validation for add-in and MCP
│   │   ├── management/commands/
│   │   │   └── create_local_user.py # Admin creates/updates a local sign-in user and role
│   │   ├── migrations/              # 0002_roles creates the viewer/analyst/admin groups
│   │   ├── admin.py, serializers.py
│   │   ├── views.py                 # /auth/csrf, login, refresh, logout, me
│   │   ├── urls.py
│   │   └── tests/
│   ├── taxonomy/
│   │   ├── models.py                # ClassificationSystem, IndustryCode (pgvector embedding, HNSW index), CodeConcordance
│   │   ├── sources.py               # Official download URLs, licences, allowed hosts, system metadata
│   │   ├── builders.py              # Official downloads → normalised code and concordance CSV rows (pure, tested offline)
│   │   ├── services.py              # search_codes() (pgvector, keyword fallback), crosswalk()
│   │   ├── embeddings.py            # Ollama embeddings client (nomic-embed-text, 768-d, task prefixes)
│   │   ├── management/commands/
│   │   │   ├── fetch_taxonomy.py    # Download raw files, write manifest.json, rebuild CSVs (--offline: from raw/)
│   │   │   ├── load_taxonomy.py     # Idempotent upsert of codes and concordances from CSV
│   │   │   └── embed_codes.py       # Fill missing embeddings; restartable, --force to recompute
│   │   ├── views.py, urls.py        # /taxonomy/codes/search, /taxonomy/codes/{system}/{code} (serializers inline)
│   │   └── tests/
│   ├── sources/
│   │   ├── models.py                # DataSource, Dataset, RawSnapshot
│   │   ├── registry.py              # Connector registry by slug
│   │   ├── ingest.py                # connector → snapshot → FactDraft → ledger Fact; verify_fact() re-checks the snapshot
│   │   ├── snapshots.py             # Save raw response: redact, SHA-256, store once per (source, hash)
│   │   ├── connectors/
│   │   │   ├── base.py              # Connector interface (discover/fetch/normalise/cite), FactDraft, SeriesRef
│   │   │   ├── census_common.py     # Shared Census Data API code: header row, $1,000 → dollars
│   │   │   ├── census_cbp.py        # County Business Patterns: establishments, employment, payroll
│   │   │   ├── census_econ.py       # Economic Census: establishments, sales/receipts (2022 NAICS)
│   │   │   ├── census_nonemployer.py   # Nonemployer Statistics (5-digit NAICS; 6-digit falls back to parent)
│   │   │   ├── bea.py               # BEA GDP by Industry value added (key echoed in body is scrubbed)
│   │   │   ├── world_bank.py        # World Bank Indicators: GDP, population (no key)
│   │   │   ├── mospi.py             # MoSPI eSankhyiki ASI by NIC 2008 (paged, ₹ lakh → rupees)
│   │   │   ├── sec_edgar.py         # SEC EDGAR XBRL company facts: annual revenue (tier B)
│   │   │   ├── data_commons.py      # Data Commons v2 observations; original source URL kept
│   │   │   ├── sdmx_base.py         # Planned: shared SDMX adapter (sdmx1); connectors below are later phases
│   │   │   ├── bls.py
│   │   │   ├── eurostat.py
│   │   │   ├── oecd.py
│   │   │   ├── ilostat.py           # Bulk files via DuckDB + SDMX
│   │   │   ├── undata.py
│   │   │   ├── comtrade.py
│   │   │   ├── data_gov_in.py
│   │   │   ├── companies_house.py
│   │   │   ├── gleif.py
│   │   │   ├── openalex.py
│   │   │   └── adzuna.py
│   │   ├── management/commands/
│   │   │   ├── sync_sources.py      # Upsert data/sources/data_sources.json into sources_datasource
│   │   │   └── fetch_series.py      # Fetch one series and record its facts (manual checks)
│   │   ├── tasks.py                 # Planned: Celery fetch_series, health_check, freshness_check
│   │   ├── serializers.py, views.py, urls.py   # /sources, /sources/{slug}, signed snapshot download
│   │   └── tests/
│   │       ├── cassettes/           # VCR.py recorded responses, one YAML per connector (keys redacted)
│   │       └── test_connectors.py   # Connector tests replayed from cassettes
│   ├── evidence/
│   │   ├── search.py                # SearXNG client, Tavily fallback
│   │   ├── fetcher.py               # Safe fetcher (SSRF controls)
│   │   ├── extract.py               # Trafilatura + LLM schema extraction
│   │   ├── validate.py              # Value-in-quote, quote-in-page checks
│   │   ├── published.py             # Large-firm report handling, tier C/D
│   │   ├── tasks.py
│   │   └── tests/
│   │       └── fixtures/injection_pages/   # Prompt-injection test pages
│   ├── ledger/
│   │   ├── models.py                # Fact, Assumption, AssumptionHistory, PublishedReport (DB CHECK constraints)
│   │   ├── services.py              # create_fact() (idempotent), supersede_fact(), create_assumption(),
│   │   │                            #   update_assumption() (version check → 412 on conflict, history kept)
│   │   ├── serializers.py, views.py, urls.py   # /facts/{id}, /facts/{id}/snapshot; /published-figures in Phase 2
│   │   └── tests/
│   ├── calc/                        # No models of its own; pure Python except persist.py and lineage.py
│   │   ├── values.py                # CalcValue: an input that is a fact, an assumption or an earlier node
│   │   ├── engine.py                # Run a registered formula on traced inputs → calc node (units and currency checked)
│   │   ├── formulas/
│   │   │   ├── registry.py          # formula_id → versioned function with typed inputs
│   │   │   ├── tam.py               # bottom_up.v1, top_down.v1, supply_side.v1, trade_flow.v1, published.v1
│   │   │   ├── sam.py               # sam.top_down.v1, sam.bottom_up.v1
│   │   │   └── som.py               # som.top_down.v1, som.bottom_up.v1
│   │   ├── ranges.py                # Interval arithmetic on low/base/high, seeded Monte Carlo
│   │   ├── units.py                 # Unit and currency normalisation (conversion is itself a calc node)
│   │   ├── triangulate.py           # Weights (tier × freshness), central value, divergence detection
│   │   ├── grading.py               # Grade A–D from tiers, data age, method agreement (settings.CALC_GRADING)
│   │   ├── persist.py               # Write nodes, inputs, method runs and results to the lineage tables
│   │   ├── lineage.py               # verify_lineage(): walk and recompute every node back to facts and assumptions
│   │   └── tests/                   # Engine, lineage, ranges (property-based tests with hypothesis)
│   ├── agent/                       # No models; LangGraph orchestration
│   │   ├── graph.py                 # Node wiring, interrupt for code confirmation
│   │   ├── state.py                 # Graph state (Pydantic)
│   │   ├── nodes/
│   │   │   ├── parse_question.py
│   │   │   ├── map_codes.py
│   │   │   ├── plan_methods.py
│   │   │   ├── fetch_official.py
│   │   │   ├── gather_evidence.py
│   │   │   ├── propose_assumptions.py
│   │   │   ├── calculate.py
│   │   │   ├── triangulate_and_grade.py
│   │   │   └── write_report.py
│   │   ├── llm/
│   │   │   ├── gateway.py           # LiteLLM wrapper with confidentiality routing
│   │   │   ├── schemas.py           # MarketSpec, ExtractionResult, AssumptionProposal
│   │   │   └── prompts/             # Versioned prompt templates (.md)
│   │   ├── citation_validator.py
│   │   ├── tasks.py                 # Celery entry points: run_estimate, resume_estimate
│   │   └── tests/
│   ├── estimates/
│   │   ├── models.py                # Estimate, EstimateStep, CodeMapping, SamSegment, SomSetting,
│   │   │                            # MethodRun, CalcNode, CalcInput, EstimateResult, Narrative
│   │   ├── services.py              # create_estimate(), confirm_codes(), recalculate(), cancel()
│   │   ├── events.py                # SSE stream (Redis pub/sub → text/event-stream)
│   │   ├── narrative.py             # Placeholder rendering + HTML sanitising
│   │   ├── management/commands/
│   │   │   └── build_demo_tam.py    # Phase 1 gate: bottom-up + top-down US TAM from ledger facts, lineage verified
│   │   ├── serializers.py, views.py, urls.py
│   │   └── tests/                   # Model constraint tests
│   ├── exports/
│   │   ├── models.py                # ExportFile
│   │   ├── builders/
│   │   │   ├── xlsx.py              # openpyxl: Estimate, SAM-SOM, Methods, Assumptions, Sources
│   │   │   ├── pdf.py               # WeasyPrint
│   │   │   └── prov_json.py
│   │   ├── templates/exports/report.html
│   │   ├── tasks.py
│   │   ├── serializers.py, views.py, urls.py
│   │   └── tests/
│   ├── templates_app/               # Industry templates ("templates" clashes with Django's folder name)
│   │   ├── models.py                # IndustryTemplate
│   │   ├── services.py, serializers.py, views.py, urls.py
│   │   └── tests/
│   ├── audit/
│   │   ├── models.py                # AuditEvent (append-only)
│   │   ├── services.py              # record_event(): the only way audit rows are written
│   │   ├── migrations/
│   │   │   └── 0002_append_only.py  # Postgres trigger: UPDATE/TRUNCATE blocked; DELETE only for the retention job
│   │   ├── admin.py                 # Read-only admin
│   │   ├── views.py, urls.py        # GET /audit-events, admin only
│   │   └── tests/
│   ├── evaluation/
│   │   ├── models.py                # BenchmarkCase, BenchmarkRun
│   │   ├── management/commands/run_benchmarks.py
│   │   └── tests/
│   └── mcp_server/
│       ├── server.py                # MCP tools: estimate_tam, get_estimate, get_fact, list_sources
│       └── tests/
├── data/
│   ├── sources/data_sources.json    # data_source seed: tiers, licences, rate limits, key variable names
│   ├── taxonomy/                    # Versioned code lists and concordances (CSV) with source URLs
│   │   ├── README.md                # What each folder holds, where it comes from, how to rebuild, counts
│   │   ├── manifest.json            # Source URL, licence, retrieval time, SHA-256 of each raw download
│   │   ├── <system>/codes.csv       # naics_2022, isic_r4, nic_2008, nace_r2_1, uk_sic_2007, hs_2022
│   │   │                            #   (hs_2022/ is git-ignored for licence reasons; rebuild locally)
│   │   ├── concordances/            # <from>__<to>.csv code-to-code links
│   │   └── raw/                     # Official downloads (git-ignored; re-fetched by fetch_taxonomy)
│   └── benchmarks/
│       ├── README.md                # Rules for reference ranges
│       └── cases.csv                # Evaluation set (30–50 industries)
└── tests/
    ├── fixtures.py                  # Shared pytest fixtures (users per role, API clients, CSRF, isolation)
    ├── factories.py                 # factory_boy
    ├── test_settings.py             # Phase 0 guards on settings (no default allow)
    ├── test_local_services.py       # Opt-in checks that local Docker services and Ollama are up
    └── test_permissions_matrix.py   # Every endpoint × role × ownership
```

Security headers, request IDs, the body limit and the error envelope are tested in `core/tests/test_api_plumbing.py`.

Rules:

- Views stay thin: validate with a serializer, check permissions, call a service, serialize the result.
- `calc/` and `agent/` import from `ledger` and `estimates` services, never the other way round.
- Connectors know nothing about estimates; they return `FactDraft` objects.
- Only `agent/llm/gateway.py` talks to LLM providers.
- Only `evidence/fetcher.py` and `core/http.py` make outbound HTTP calls.

---

## 3. Frontend (web app)

```
frontend/
├── package.json
├── package-lock.json
├── vite.config.ts                   # Tailwind plugin, /api proxy to :8000, Vitest config
├── tsconfig.json
├── .oxlintrc.json
├── index.html
├── .env.example                     # VITE_API_BASE_URL only; no secrets
├── src/
│   ├── main.tsx
│   ├── app/
│   │   ├── App.tsx
│   │   ├── router.tsx               # Lazy-loaded routes
│   │   ├── providers.tsx            # QueryClient, Toaster (token classes), AuthProvider
│   │   ├── ErrorPage.tsx            # Router errorElement (404, stale chunk, crash)
│   │   ├── NotFoundPage.tsx
│   │   └── index.css                # Imports Tailwind, theme.css and Sonner's stylesheet; nothing else
│   ├── theme/                       # THE single source of look and feel
│   │   ├── theme.css                # Brand primitives, semantic tokens (@theme), layout/motion scales, base styles
│   │   ├── tokens.ts                # Token names for JS (chart series, grade tones, cssColor()); no values
│   │   └── brand.ts                 # Product name, tagline, logo imports
│   ├── assets/brand/                # Logo files
│   ├── api/
│   │   ├── client.ts                # fetch wrapper: credentials: "include", CSRF header, error envelope, refresh-on-401
│   │   ├── generated/               # Types generated from the OpenAPI schema
│   │   ├── estimates.ts
│   │   ├── facts.ts
│   │   ├── sources.ts
│   │   ├── taxonomy.ts
│   │   └── exports.ts
│   ├── auth/
│   │   ├── AuthProvider.tsx         # Calls /auth/me on load
│   │   ├── ProtectedRoute.tsx       # Loading state until auth resolves; role checks for UX
│   │   └── usePermissions.ts
│   ├── features/
│   │   ├── estimates/
│   │   │   ├── pages/
│   │   │   │   ├── EstimateListPage.tsx
│   │   │   │   ├── NewEstimatePage.tsx      # Chat-style question input
│   │   │   │   └── EstimateDetailPage.tsx
│   │   │   ├── components/
│   │   │   │   ├── QuestionForm.tsx
│   │   │   │   ├── ProgressTimeline.tsx     # SSE-driven
│   │   │   │   ├── CodeConfirmation.tsx
│   │   │   │   ├── ResultCards.tsx          # TAM / SAM / SOM ranges + grade (MetricCard)
│   │   │   │   ├── MethodTree.tsx
│   │   │   │   ├── SourceLedger.tsx         # Sources tab: every figure used, with its source
│   │   │   │   ├── ActivityLog.tsx          # Activity tab: step log
│   │   │   │   ├── FailedCallout.tsx        # error_code → plain-language message (errorMessages.ts)
│   │   │   │   ├── KeyAssumptions.tsx       # Read-only assumptions on Overview
│   │   │   │   ├── AssumptionEditor.tsx
│   │   │   │   ├── SamSomSettings.tsx
│   │   │   │   ├── PublishedComparison.tsx
│   │   │   │   └── Narrative.tsx            # Renders sanitised HTML, data-ref → FactDrawer
│   │   │   ├── hooks/
│   │   │   │   ├── useEstimate.ts
│   │   │   │   ├── useEstimateEvents.ts     # EventSource with reconnect
│   │   │   │   └── useUpdateAssumption.ts
│   │   │   └── schemas.ts                   # Zod schemas
│   │   ├── facts/
│   │   │   └── components/FactDrawer.tsx    # Provenance panel: source, period, quote, snapshot link
│   │   ├── published/
│   │   │   └── components/PublishedFigureForm.tsx
│   │   ├── sources/pages/SourcesPage.tsx
│   │   ├── exports/components/ExportMenu.tsx
│   │   └── admin/pages/                     # Templates, audit log (admin role)
│   ├── components/
│   │   ├── ui/                              # Radix + cva primitives on theme tokens: Button, Field/Input/Select, Dialog, Drawer, Tabs, Table, Callout, …
│   │   ├── data/                            # Domain display: Money, MetricCard, GradeBadge, TierBadge, StatusBadge, Stepper, charts/RangeChart
│   │   ├── layout/                          # AppShell, TopBar, Sidebar, MobileNav, PageHeader, Breadcrumbs
│   │   └── brand/                           # Logo, AccentRule
│   ├── dev/StyleguidePage.tsx               # /_styleguide: tokens, contrast ratios, every component state (dev builds only)
│   ├── lib/
│   │   ├── decimal.ts                       # String-number formatting (no float maths on values)
│   │   └── format.ts                        # Currency, ranges, dates
│   └── types/
└── tests/
    ├── setup.ts                             # jest-dom matchers, jsdom stubs (ResizeObserver, pointer capture)
    ├── unit/                                # Vitest + Testing Library
    └── e2e/                                 # Playwright
```

---

## 4. Excel add-in

```
addin/
├── package.json
├── manifest.xml                     # Shared runtime, custom functions namespace "TAM", SSO (WebApplicationInfo)
├── webpack.config.js                # From the Office Yeoman generator
├── tsconfig.json
├── src/
│   ├── functions/
│   │   ├── functions.ts             # TAM.ESTIMATE, TAM.RANGE, TAM.SOURCE
│   │   └── functions.json           # Generated metadata
│   ├── taskpane/
│   │   ├── taskpane.html
│   │   ├── index.tsx                # React app reusing frontend/src/components/ui
│   │   └── SourcesPane.tsx          # Sources behind the selected cell; code confirmation
│   ├── auth/officeSso.ts            # getAccessToken, in-memory only
│   └── api/client.ts                # Bearer-token client to /api/v1
└── tests/
```

---

## 5. Configuration files

| File | Purpose | Committed? |
| --- | --- | --- |
| `backend/.env.example` | Names of required variables: `DJANGO_SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`, `ENTRA_CLIENT_SECRET`, `CENSUS_API_KEY`, `BEA_USER_ID`, `BLS_API_KEY`, `COMTRADE_SUBSCRIPTION_KEY`, `DATA_GOV_IN_API_KEY`, `COMPANIES_HOUSE_API_KEY`, `DATA_COMMONS_API_KEY`, `OPENALEX_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `TAVILY_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `OLLAMA_BASE_URL` (default `http://localhost:11434`), `OLLAMA_CHAT_MODEL`, `OLLAMA_EMBED_MODEL` (default `nomic-embed-text`), `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` (read by `docker-compose.dev.yml`), `REDIS_PASSWORD`, `SEARXNG_BASE_URL`, `STORAGE_*`, `SEC_USER_AGENT` | Yes (dummy values) |
| `backend/.env` | Real values for local development | **No** (git-ignored) |
| `frontend/.env.example` | `VITE_API_BASE_URL` | Yes |
| `addin/manifest.xml` | Add-in manifest | Yes (no secrets) |
| `infra/searxng/settings.yml` | Search engine config; `secret_key` read from environment | Yes (no secrets) |

---

## 6. Naming conventions

- Python: `snake_case` modules and functions, `PascalCase` classes; Django apps are plural nouns where natural.
- TypeScript: `PascalCase.tsx` for components, `camelCase.ts` for hooks and utilities; hooks start with `use`.
- Connector modules named by source slug (`census_cbp.py` ↔ `sources_datasource.slug = 'census_cbp'`).
- Formula IDs: TAM methods `<method>.v<n>` (`bottom_up.v1`); SAM/SOM `<measure>.<route>.v<n>` (`sam.top_down.v1`). Never change a published version; add `v2`.
- Prompt files: `agent/llm/prompts/<node>.v<n>.md`; the version used is stored on each narrative and step.
