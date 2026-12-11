# Architecture — TamSquare

Status: Draft for approval · Version 0.2 · 10 Dec 2026

TamSquare is a traceable TAM agent (repository: `TamSquare` on GitHub). It sizes any market (TAM, SAM, SOM) by running several estimation methods over free official data and published research, and it ties every number in its output to a recorded source. The AI plans and explains; it never produces a number. Numbers come only from data connectors, cited web evidence and a deterministic calculator.

Related documents: `database_schema.md`, `api_contracts.md`, `security.md`, `file_structure.md`, `build_plan.md`.

---

## 1. Goals and non-goals

**Goals**

1. Answer a plain-language market-sizing question with TAM, SAM and SOM, each as a low / base / high range, a confidence grade (A–D) and a method tree.
2. Make every figure traceable: source, dataset or series ID, request URL, data period, release date, retrieval time, and the saved raw response or quoted sentence.
3. Cover niche industries through industry-code crosswalks, a "parent industry × niche share" method and proxy signals.
4. Use the latest available data, at zero data cost, from free official APIs and publicly published research.
5. Serve one backend to three clients: web chat app, Excel add-in, MCP server.

**Non-goals (current scope)**

- Paid research databases (Statista, IBISWorld, Gartner and similar).
- Account-by-account sales planning for SOM.
- Multi-year forecasting beyond rolling data forward with a stated growth rate.
- Multi-tenant SaaS billing and external customer onboarding.

---

## 2. Core principle: no free-floating numbers

Every number shown to a user is one of three record types stored in the fact ledger:

| Record | Meaning | Example |
| --- | --- | --- |
| **Fact** | A value taken from a source, with full provenance | US establishments in NAICS 541940, CBP 2023 |
| **Assumption** | A value chosen where data is missing, with low/high range and rationale | 35% of clinics could adopt cloud software (25–50%) |
| **Calc node** | A value computed by a registered formula from facts, assumptions or other calc nodes | Bottom-up TAM = clinics × adoption × annual spend |

Rules enforced in code:

1. The LLM writes narrative text with placeholders (`{{fact:<uuid>}}`, `{{assumption:<uuid>}}`, `{{node:<uuid>}}`, `{{result:TAM.base}}`). The **citation validator** rejects any narrative containing a numeral that is not inside a placeholder (years and list numbering are whitelisted by pattern).
2. A web-sourced fact is accepted only if its value appears in its stored quote after unit normalisation.
3. A calc node is accepted only if every input resolves to a fact, assumption or calc node of the same estimate revision.
4. Published research figures from large firms are tier C (method disclosed) or tier D (no traceable method). Tier D can never set a central value.

---

## 3. System context

```
 Users ──► Web chat app (React) ─┐
 Users ──► Excel add-in (Office.js)─┼──► Backend API (Django + DRF) ──► Celery workers ──► Free data APIs
 Assistants ──► MCP server ──────┘            │                         │                   (Census, BEA, BLS, SEC,
                                              │                         │                    Eurostat, OECD, World Bank,
                                              ▼                         │                    ILOSTAT, UNdata, Comtrade,
                                        PostgreSQL + pgvector ◄─────────┤                    MoSPI, data.gov.in,
                                        Redis (cache, queue, limits)    │                    Companies House, GLEIF,
                                        Object storage (raw snapshots)  │                    Data Commons, OpenAlex, Adzuna)
                                                                        ├──► Web search (SearXNG, Tavily fallback)
                                                                        └──► LLM gateway (LiteLLM → Groq / Gemini / local Ollama)
 Identity: Microsoft Entra ID (SSO) (planned; local sign-in for now, AD-13)        Secrets: Azure Key Vault (or environment variables in development)
```

Assumed hosting is Azure, because the organisation already uses Microsoft 365. This is an assumption to confirm in Phase 0; nothing in the design depends on Azure-only services except Key Vault and Blob Storage, which have direct equivalents elsewhere.

---

## 4. Components

### 4.1 Clients

| Client | Purpose | Talks to | Auth |
| --- | --- | --- | --- |
| Web chat app | Main UI: ask, confirm codes, view ranges, method tree, source ledger, edit assumptions, export | `/api/v1/*` (same origin) + SSE | HttpOnly cookie session (JWT) after Entra SSO (planned; local sign-in for now, AD-13) |
| Excel add-in | `=TAM.ESTIMATE(...)` custom function + task pane listing sources behind a cell | `/api/v1/*` | Office SSO bearer token (Entra), held in memory only |
| MCP server | Exposes `estimate_tam`, `get_estimate`, `get_fact`, `list_sources` to Teams/Copilot, Claude, ChatGPT | Internal service layer (same codebase) | Entra OAuth; stretch goal |

### 4.2 Backend API (Django + DRF)

- Validates input, enforces role-based access, applies rate limits.
- Creates estimates, enqueues Celery jobs, streams progress over Server-Sent Events.
- Serves results, facts, assumptions, exports.
- Business logic lives in `services.py` modules per app, not in views.

### 4.3 Agent orchestrator (LangGraph)

A state graph with explicit nodes and one human checkpoint:

| # | Node | Uses AI? | Output |
| --- | --- | --- | --- |
| 1 | `parse_question` | Yes (structured output, Pydantic schema) | `MarketSpec`: product, buyer type, geographies, year, currency, B2B/B2C, SAM segments, SOM horizon |
| 2 | `map_codes` | Partly: pgvector search proposes codes, LLM ranks | Candidate industry/product codes with confidence |
| 3 | `await_confirmation` | No | Pauses until the user confirms or edits codes (LangGraph interrupt) |
| 4 | `plan_methods` | Yes, constrained to a registered method list | Method plan: which methods, which inputs each needs |
| 5 | `fetch_official` | No | Facts from connectors (parallel Celery tasks) |
| 6 | `gather_evidence` | Yes for query writing and extraction; validated | Tier C/D facts with quotes (prices, adoption rates, published estimates) |
| 7 | `propose_assumptions` | Yes, with ranges and rationale; flagged as assumptions | Assumption records for every gap |
| 8 | `calculate` | No | Calc nodes and method results (deterministic) |
| 9 | `triangulate_and_grade` | No | Weighted central value, divergence flags, grades |
| 10 | `write_report` | Yes, placeholders only | Narrative passed through the citation validator |

Graph state is checkpointed in PostgreSQL so a failed step can resume without redoing earlier steps. Each node writes an `estimate_step` row that drives the progress stream.

### 4.4 Connectors

Every source is one adapter implementing the same interface:

```python
class SourceConnector(Protocol):
    slug: str                      # e.g. "census_cbp"
    default_tier: Tier             # A for official statistics

    def discover(self, query: SeriesQuery) -> list[SeriesRef]: ...
    def fetch(self, ref: SeriesRef) -> RawResponse: ...          # HTTP only, rate-limited, snapshot saved
    def normalise(self, raw: RawResponse, ref: SeriesRef) -> list[FactDraft]: ...
    def cite(self, ref: SeriesRef) -> Citation: ...               # human-readable citation + URL; `cite_fact(fact)` cites a stored fact, computed when read (fact API, exports), never stored
```

- Rate limits and quotas live in the `data_source` table and are enforced by a Redis token bucket shared by all workers.
- Every HTTP response is stored as a raw snapshot (SHA-256 content hash) before normalisation.
- Responses are cached by `(source, series, parameters, release)`; most questions are served from cache.
- SDMX sources (Eurostat, OECD, ILOSTAT, UNdata) share one SDMX base adapter built on the `sdmx1` library.
- Bulk sources (ILOSTAT bulk files, Comtrade bulk where permitted) are loaded into DuckDB files for fast local queries.

Initial connector set: Data Commons, Census CBP, Census Economic Census, Census Nonemployer, BEA, BLS, SEC EDGAR, Eurostat, OECD, World Bank, ILOSTAT, UNdata, UN Comtrade, MoSPI eSankhyiki, data.gov.in, Companies House, GLEIF, OpenAlex, Adzuna.

### 4.5 Web evidence pipeline

1. Query generation (LLM) → search via SearXNG (self-hosted) with Tavily as fallback.
2. **Safe fetcher**: HTTPS only, blocks private/loopback/link-local/metadata IP ranges (re-checked after each redirect), size and time limits, no cookies sent, polite per-domain pacing.
3. Text extraction with Trafilatura.
4. Extraction (LLM, fixed schema): value, unit, scope, period, quote, page reference.
5. Validation: value must appear in quote; scope and period must be present; result stored as a tier C or D fact.

Published research from large firms (McKinsey, PwC, EY, Deloitte and others) passes through the same pipeline and is also recorded as a `published_report` with `method_disclosed` true/false, which sets tier C or D.

### 4.6 Taxonomy service

- Classification systems: NAICS 2022, NACE Rev. 2.1, NIC 2008, ISIC Rev. 4, HS 2022, UK SIC 2007.
- Official concordance tables loaded as `code_concordance` rows.
- Code descriptions embedded with `nomic-embed-text` served by the local Ollama install (768 dimensions) and searched with pgvector. No code text leaves the machine.

### 4.7 Calculation engine

- Pure Python (pandas, NumPy), no network, no AI.
- Formulas are registered functions with an ID and version (`bottom_up.v1`, `top_down.v1`, `sam.top_down.v1`, `som.bottom_up.v1`, …).
- Ranges: low/base/high propagate through each formula; an optional Monte Carlo mode (seeded, reproducible) gives percentile ranges.
- Triangulation: weight per method = tier weight × freshness weight; tier D inputs cannot move the central value.
- Divergence: methods more than 2× apart flag the estimate and name the input with the largest contribution to the gap.
- Grading: A–D from source tiers, data age and method agreement. Thresholds are configuration, tuned on the evaluation set.

Recalculation after an assumption edit runs synchronously in the API (target under 1 second) and creates a new estimate revision; no AI call is made.

### 4.8 Citation validator

Runs on every narrative before it is stored or shown. Rejected narratives are regenerated up to 2 times, then the report falls back to a template-only summary.

### 4.9 Exports

- Excel (openpyxl): sheets Estimate, SAM-SOM, Methods, Assumptions, Sources; every Sources row hyperlinked, with a Citation column built by the source connector.
- PDF (WeasyPrint) from a server-rendered template.
- Lineage JSON in a W3C PROV-style structure; each fact entity carries `tam:citation`.

Exports run as Celery jobs and are stored with a short-lived download URL.

---

## 5. Main flows

### 5.1 New estimate

1. Client `POST /api/v1/estimates` with the question → `202 Accepted`, estimate status `queued`.
2. Worker runs `parse_question`, `map_codes` → status `awaiting_confirmation`; SSE event `codes_proposed`.
3. User confirms codes (`POST /estimates/{id}/code-mappings/confirm`) → status `running`.
4. Workers fetch official data and evidence in parallel; facts stored; SSE `step_completed` events.
5. Assumptions proposed for gaps; calculation, triangulation, grading run.
6. Report written and validated → status `completed`; SSE `completed`.

### 5.2 Assumption edit

`PATCH /estimates/{id}/assumptions/{assumption_id}` with `If-Match` version → calculator reruns synchronously → new revision results returned. Narrative is marked stale and regenerated in the background.

### 5.3 Excel custom function

`=TAM.ESTIMATE("vet practice software","IN",2026)` → add-in calls the same create endpoint → cell shows `Calculating…` → add-in polls `GET /estimates/{id}/summary` → cell shows the base TAM; the task pane lists the sources behind it.

---

## 6. Technology stack

| Layer | Choice | Reason |
| --- | --- | --- |
| Backend language | Python 3.12 | Best ecosystem for statistics data, SDMX, pandas, LangGraph |
| Web framework | Django 5.2 LTS + Django REST Framework | Team familiarity; migrations, admin, auth, permissions |
| Async jobs | Celery + Redis | Parallel fetching; long jobs off the request path |
| Progress streaming | Server-Sent Events (Django ASGI) | One-way progress updates; simpler than WebSockets |
| Agent orchestration | LangGraph | Explicit state graph, checkpoints, human confirmation |
| LLM access | LiteLLM | Swap Groq / Gemini / local Ollama without code change |
| Local models | Ollama (installed natively on the developer machine, `http://localhost:11434`) | `nomic-embed-text` for code embeddings; `llama3.1:8b` for chat and extraction on `confidential` estimates (slow on CPU, accepted) |
| Structured AI output | Pydantic v2 | Schema-validated LLM responses |
| HTTP client | httpx | Timeouts, retries, HTTP/2 |
| SDMX | sdmx1 | One library for Eurostat, OECD, ILOSTAT, UNdata |
| Calculation | pandas, NumPy | Deterministic, testable |
| Page extraction | Trafilatura | Clean article text |
| Web search | SearXNG (self-hosted) + Tavily fallback | Free, no quota (SearXNG); 1,000 free credits/month (Tavily) |
| Database | PostgreSQL 16 + pgvector (Docker image `pgvector/pgvector:pg16` locally) | Relational integrity for lineage; vector search for codes |
| Bulk analytics | DuckDB | Query large bulk files without loading into Postgres |
| Cache / broker / rate limits | Redis | One component for three jobs |
| Object storage | Azure Blob (prod), local folder (dev) | Raw snapshots and export files |
| Exports | openpyxl, WeasyPrint | Excel with Sources sheet; PDF |
| MCP | Official Python MCP SDK | Same service layer as the API |
| Frontend | React 19, TypeScript 7, Vite 8, Tailwind CSS 4, oxlint | Team standard; current Vite template (ADR AD-12) |
| Routing / server state | React Router, TanStack Query | Team standard |
| UI primitives | Radix UI, Lucide icons, Sonner, class-variance-authority | Accessible components; variants declared once with cva |
| Theme | One file, `frontend/src/theme/theme.css` (Preferred Square brand: Josefin Sans headings, Helvetica body, light only) | Every colour, font, radius, shadow, size and motion value lives there; changing the look means editing that file only. `--color-*: initial` removes Tailwind's default palette, so only theme tokens exist. `npm run lint:theme` (part of `npm run lint`, so CI) fails on raw colours, inline styles, default palette classes and arbitrary `[…]` values outside `src/theme/`. Fonts are self-hosted (`@fontsource`) because the CSP is `style-src 'self'` |
| Forms | React Hook Form + Zod | Typed validation |
| Charts | Recharts | Range and method comparison charts |
| Excel add-in | Office.js (TypeScript), shared runtime | Custom functions + task pane |
| Auth | Microsoft Entra ID (OIDC) (planned; local sign-in for now, AD-13), djangorestframework-simplejwt cookies | SSO; HttpOnly cookie tokens |
| Logging | structlog (JSON) | Structured, secret-free logs |
| Tests | pytest, pytest-django, VCR.py, factory_boy, Vitest, Testing Library, Playwright | Offline connector tests via recorded responses |

LLM routing rule: `confidential` estimates use the local model or the pinned paid OpenAI model (`gpt-5.4-nano`, no training on inputs) and never another hosted provider (decision 11 Dec 2026); `internal` estimates use the local model or a paid tier that does not train on inputs; free hosted tiers that train on inputs are limited to `public` estimates. See `security.md` §7.1.

---

## 7. Deployment

| Environment | Purpose | Notes |
| --- | --- | --- |
| Local dev | Developer machines (Windows) | Python venv and Node run natively. PostgreSQL 16 + pgvector, Redis and SearXNG run in Docker via `infra/docker-compose.dev.yml`, ports bound to `127.0.0.1` (Postgres on 5433, Redis 6379, SearXNG 8888). Ollama runs natively (already installed), not in Docker. Celery with `--pool=solo` on Windows. |
| Staging | Pre-release testing | Same topology as production, separate secrets and database |
| Production | Internal users | Azure Container Apps or App Service (web, worker, beat), Azure Database for PostgreSQL, Azure Cache for Redis, Blob Storage, Key Vault (assumed; confirm in Phase 0) |

Processes: `web` (ASGI, Django), `worker` (Celery, queues `fetch`, `agent`, `exports`), `beat` (Celery Beat: source freshness checks, cache warmers, snapshot retention), `searxng`, `ollama` (local in development; a self-hosted server in staging and production, to be confirmed).

---

## 8. Non-functional targets

These are starting targets to validate during the build, not measured figures.

| Area | Target |
| --- | --- |
| Estimate run time | Under 3 minutes for a cached industry; under 6 minutes cold |
| Recalculation after assumption edit | Under 1 second at p95 |
| Availability | Business hours, internal tool; no formal SLA in the challenge phase |
| Traceability | 100% of displayed numbers resolve to a ledger record (enforced, tested) |
| Accuracy | Tracked on a 30–50 industry evaluation set; method agreement and benchmark error reported per release |

---

## 9. Key decisions

| ID | Decision | Alternatives considered | Reason |
| --- | --- | --- | --- |
| AD-01 | LLM never produces numbers | LLM-generated estimates with citations | Traceability is the core requirement; hallucinated numbers are undetectable otherwise |
| AD-02 | Django + DRF backend | FastAPI, Node.js | Team familiarity; auth, migrations, admin; Python data ecosystem |
| AD-03 | PostgreSQL for lineage | Graph database, MongoDB | Lineage graph is small per estimate; needs constraints and transactions |
| AD-04 | Raw response snapshots | Re-fetch on demand | Some sources (Eurostat) keep only the latest version |
| AD-05 | LangGraph orchestration | Hand-written state machine, CrewAI | Checkpoints and human-in-the-loop built in |
| AD-06 | LiteLLM gateway | Direct provider SDKs | Free tiers change; local model needed for confidential work |
| AD-07 | Large-firm reports as tier C/D | Exclude, or treat as primary | Useful signal; often lacks traceable data, so weight is limited |
| AD-08 | SSE for progress | WebSockets, polling | One-way updates; works through proxies; simple auth with cookies |
| AD-09 | API-first, thin clients | Separate backends per client | One source of truth for estimates and permissions |
