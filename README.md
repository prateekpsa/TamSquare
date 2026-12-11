# TamSquare: traceable market sizing (TAM, SAM, SOM)

TamSquare answers *"How big is this market?"* for any industry in any region. It works from **free official data**, and **every number in its answer opens to its source**.

You ask a question in plain English. An AI agent plans the work, and a person confirms the industry codes. The agent then fetches official statistics from 19 free data connectors, gathers quoted web evidence, and builds the market size with several independent methods. The result is a **range with a confidence grade**, a written report, a calculation tree and an audit trail. It is available in the web app, as Excel and PROV-JSON exports, and through an Excel add-in.

> **The rule that makes it trustworthy:** the AI plans and explains, but it never invents a number. Numbers come only from data connectors, cited web evidence and a deterministic calculator. A citation validator rejects any figure in the report that is not tied to a recorded fact or assumption.

| Deliverable | Where |
| --- | --- |
| Working demo (screens from the running app) | [docs/walkthrough.md](docs/walkthrough.md) |
| **Sample output: UK coffee shops 2026** (service industry, one geography) with methodology, calculations, data sources, key assumptions and sensitivity analysis | [docs/sample_output_uk_coffee_shops.md](docs/sample_output_uk_coffee_shops.md) |
| How to install and run | [Quick start](#quick-start) below |
| Known limitations and next steps | [Known limitations](#known-limitations-and-potential-improvements) below |
| Design documents | [Documentation](#documentation) below |

---

## Why TamSquare

### What it does better than the usual approaches

| | Buying a market research report | Asking a chatbot | **TamSquare** |
| --- | --- | --- | --- |
| Where the number comes from | A method you usually cannot see | Generated text; numbers can be invented | **Official statistics, quoted evidence and stated assumptions, each one recorded** |
| Can you trace a figure? | Rarely | No | **Yes: every figure opens to its source, period, licence and a SHA-256 snapshot** |
| Uncertainty | Single point figure | Often overconfident | **Low, base and high range with an A to D grade** |
| Change an assumption | Not possible | Re-prompt and hope | **Edit the range; results recalculate at once and the change is audited** |
| TAM to SAM to SOM | Separate work | Ad hoc | **Built in: segments and SOM settings on the same estimate** |
| Cost per estimate | Typically thousands of dollars per report | Low, but untraceable | **Near zero: free public data, local or low-cost "nano" model** |
| Time | Days to weeks, or purchase lead time | Seconds | **About 3 minutes** (the sample ran from 10:22 to 10:25) |

### Low cost by design

- **Data costs nothing.** All 21 sources are free public APIs or open data: US Census, BEA, BLS, SEC EDGAR, World Bank, OECD, Eurostat, ILOSTAT, UNdata, UN Comtrade, India's MoSPI and data.gov.in, UK Companies House, GLEIF, OpenAlex, Google Data Commons, and others. No paid data subscriptions.
- **The AI is cheap or free.** It runs on a local model (Ollama, `llama3.1:8b`) at zero marginal cost, or on a pinned low-cost hosted "nano" model when speed matters. The model only plans and explains, so a small model is enough.
- **It runs on a laptop.** The whole stack runs locally with Docker (Postgres, Redis, SearXNG) and is all open-source software: Django, React, LangGraph, LiteLLM.
- **Repeat questions cost less.** Search results are cached for 30 days and official API responses for 7 days, so a second run of a similar question avoids the paid search credits and rate limits.

### Ready to use across an organisation

- **Roles and permissions.** Viewer, analyst and admin roles, with a permission matrix tested on every API endpoint. Admins manage users in the app.
- **Confidentiality routing.** Each estimate is Public, Internal or Confidential. Confidential questions never go to free hosted models or web search providers.
- **Audit trail.** Every sign-in, estimate, code confirmation, assumption edit and export is recorded. The audit log is append-only at the database level.
- **It works where people already work.** Analysts use the web app; finance and strategy teams use the Excel add-in (`=TAM.ESTIMATE`, `=TAM.RANGE`, `=TAM.SOURCE`). Excel and PROV-JSON exports drop into existing reports.
- **Any industry, any region.** Six industry classification systems are loaded (NAICS 2022, NACE Rev. 2.1, UK SIC 2007, NIC 2008, ISIC Rev. 4, HS 2022), about 13,000 codes in all, with concordances between them and semantic search. Multiple geographies and currencies are handled, and every currency conversion is a traced step.
- **Admin control of sources.** A source catalogue shows each source's licence, attribution and health. An admin can switch a source off, and the switch is audited.
- **Security built in.** Outbound requests are limited to an allow-list of hosts and protected against SSRF. Web content is treated as data, never as instructions (prompt-injection tests). Secrets are redacted from logs and snapshots. Pre-commit secret scanning (gitleaks) is set up. See [docs/security.md](docs/security.md).
- **Ready for the cloud.** It is containerised, uses environment-based configuration, and has an Azure deployment plan ([infra/azure/README.md](infra/azure/README.md)). Microsoft Entra ID single sign-on is designed in ([ADR 0013](docs/adr/0013-local-sign-in-before-entra.md)).

### Honest about uncertainty

- **Several methods are triangulated:** bottom-up, top-down, supply-side, trade-flow and published-figure. When methods disagree by more than a set amount, the app shows a divergence warning that names the method and assumption responsible.
- **Reliability tiers:** A (official statistics), B (filings), C (published research with a method), D (press and summaries). **Tier D can never set the central value.**
- **Assumptions with no supporting fact** are labelled "Unanchored prior", their ranges are widened at least 3x, and their grade is capped.
- **When there is not enough data, it says so.** For example, it refuses India private-clinic software because no official clinic count exists, instead of producing a made-up number.

### Tested

| Area | Tests |
| --- | --- |
| Backend (Django, agent, calculator, connectors) | 1,019 passing: model constraints, property-based formula tests, connector cassettes, SSRF and prompt-injection suites, permission matrix |
| Web app | Vitest unit tests; 71 Playwright end-to-end tests; axe accessibility checks with 0 violations; Lighthouse accessibility score 1.00 |
| Excel add-in | 114 Vitest tests; sideloaded and tested in Excel desktop |
| End-to-end agent gate | 10 evaluation questions across US, UK, EU and India: 9 of 10 completed (the tenth correctly refused for lack of data), **100% of displayed numbers trace to ledger records**, no tier D figure set a central value |

---

## Results across the evaluation set

From the Phase 2 evaluation run on 11 Dec 2026 (base case TAM; full detail in [docs/evaluation_copilot_comparison.md](docs/evaluation_copilot_comparison.md)):

| Market | Geography | TamSquare base | Independent check | Lineage |
| --- | --- | --- | --- | --- |
| **Coffee shops (service industry)** | UK | **GBP 13.9B** | GBP 12.1B (independent estimate) | 100% |
| Agricultural tractors | India | INR 614B to 680B (grade B on re-run) | USD 7.92B, about INR 660B (Mordor Intelligence 2025) | 100% |
| Bicycles and e-bikes | Germany | EUR 6.7B | EUR 6.33B for 2024 (ZIV industry body) | 100% |
| Veterinary practice-management software | US | USD 574M | USD 430M (independent estimate) | 100% |
| Dental imaging equipment | US | USD 1.63B | USD 1.25B (independent estimate) | 100% |
| Restaurant POS systems | US | USD 1.12B | USD 1.6B (independent estimate) | 100% |
| India private-clinic software | India | Refused: no official data | n/a | n/a |

---

## Architecture

```
 Web app (React 19, TypeScript, Tailwind)        Excel add-in (Office.js custom functions + task pane)
                     \                              /
                      v                            v
               Django REST API (/api/v1, JWT cookies or bearer tokens, roles, audit)
                      |                         |
           Celery workers (fetch, agent, exports)   Server-sent events for live progress
                      |
        LangGraph agent: parse question -> map codes -> [person confirms] -> plan methods
        -> fetch official data -> gather web evidence -> propose assumptions
        -> calculate -> triangulate and grade -> write report (citation-validated)
                      |
   +------------------+--------------------+-----------------------+
   | 19 data           | Evidence pipeline  | Deterministic          |
   | connectors        | SearXNG / Tavily,  | calculator: 13 formulas,|
   | (Census, BEA, BLS,| safe fetcher,      | interval ranges,       |
   | World Bank, OECD, | value-in-quote     | triangulation,         |
   | Eurostat, ...)    | validation         | grading, FX nodes      |
   +-------------------+--------------------+------------------------+
                      |
   PostgreSQL 16 + pgvector (fact ledger, lineage, taxonomy embeddings, append-only audit)
   Redis (queues, rate limits, caches)      Ollama (local LLM and embeddings) / LiteLLM gateway
```

Details: [docs/architecture.md](docs/architecture.md).

### Repository layout

```
backend/    Django API, Celery workers, LangGraph agent, connectors, calculator (Python 3.12, uv)
frontend/   Web app (React 19, TypeScript, Vite, Tailwind CSS)
addin/      Excel add-in (Office.js, React task pane)
infra/      Docker Compose for local services, SearXNG config, Azure plan
scripts/    One-command setup (Windows and macOS/Linux), code generation
docs/       Design documents, walkthrough, sample output
```

---

## Quick start

### Prerequisites

| Tool | Version | Notes |
| --- | --- | --- |
| Python | 3.12 | via the `py` launcher on Windows |
| uv | latest | installed by the setup script if missing |
| Node.js | 24 | npm 11 |
| Docker Desktop | running | Postgres, Redis, SearXNG |
| Ollama | running | native install; the setup script pulls the models |

### 1. One-command setup

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File scripts\dev-setup.ps1
```

```bash
# macOS or Linux
scripts/dev-setup.sh
```

The script is safe to run more than once. It:

1. Creates `backend/.env` from `backend/.env.example` with random secrets.
2. Starts PostgreSQL 16 with pgvector (`127.0.0.1:5433`), Redis (`127.0.0.1:6379`) and SearXNG (`127.0.0.1:8888`) in Docker.
3. Installs the backend (`uv sync`) and frontend (`npm ci`) dependencies.
4. Runs the database migrations, loads the data-source catalogue and loads the industry taxonomies.
5. Pulls the Ollama models `llama3.1:8b` and `nomic-embed-text`.
6. Runs Django's system check and the local-service tests.

### 2. Add API keys (all free)

Edit `backend/.env`. A source without its key fails with a clear message, and the other sources still work.

| Variable | Used by | Get it from |
| --- | --- | --- |
| `CENSUS_API_KEY` | US Census (CBP, Economic Census, Nonemployer) | api.census.gov (free) |
| `BEA_USER_ID` | US BEA | apps.bea.gov (free) |
| `DATA_COMMONS_API_KEY` | Google Data Commons | free registration |
| `SEC_USER_AGENT` | SEC EDGAR | a contact string, e.g. `TamSquare/0.1 you@company.com` |
| `OPENAI_API_KEY` (optional) | Faster runs with the pinned nano model | Without it, everything runs on the local Ollama model |
| Others (optional) | BLS, UN Comtrade, data.gov.in, Companies House, Adzuna, Tavily | Variable names are in `backend/.env.example` |

World Bank, OECD, Eurostat, ILOSTAT, UNdata, GLEIF and MoSPI need no key.

### 3. Create your sign-in user

From `backend/`:

```powershell
py -3.12 -m uv run python manage.py create_local_user --email you@company.com --name "Your Name" --role admin
```

On macOS and Linux, write `uv run` instead of `py -3.12 -m uv run` in every command.

### 4. Start the app (three terminals)

```powershell
# Terminal 1, from backend/: API
py -3.12 -m uv run uvicorn config.asgi:application --reload --port 8000

# Terminal 2, from backend/: worker
py -3.12 -m uv run celery -A config worker -Q fetch,agent,exports --pool=solo -l info

# Terminal 3, from frontend/: web app
npm run dev
```

Open **http://127.0.0.1:5173**, sign in, choose **New estimate**, and ask, for example:

> What is the UK market for coffee shops (licensed and unlicensed cafes) in 2026, in GBP?

Confirm the proposed industry codes. The estimate finishes in a few minutes with a hosted nano model; on a laptop CPU with the local model, allow longer.

Health check: `http://127.0.0.1:8000/health/ready` returns 200 when the database and Redis are reachable (check that the worker terminal is running separately).

### 5. Optional: improve industry search

```powershell
py -3.12 -m uv run python manage.py embed_codes   # about an hour on CPU; you can stop and resume it
```

Until it finishes, industry search falls back to keyword matching.

### Command-line alternatives (no browser)

```powershell
# A full estimate in the foreground, printing every step, result and lineage check
py -3.12 -m uv run python manage.py run_estimate "What is the UK market for coffee shops (licensed and unlicensed cafes) in 2026, in GBP?" --email you@company.com --auto-confirm

# Two-method US TAM with a lineage check, no language model needed
py -3.12 -m uv run python manage.py build_demo_tam --offline

# The 10-question evaluation set
py -3.12 -m uv run python manage.py run_evaluation
```

### Excel add-in

See [addin/README.md](addin/README.md). From `addin/`, run `npm install`, then `npm run dev-server`, then sideload `manifest.xml` into Excel desktop.

### Running the tests

```powershell
# backend/: needs no keys and no network (recorded API responses)
py -3.12 -m uv run pytest

# frontend/
npm run lint ; npm run typecheck ; npm test ; npx playwright test

# addin/
npm test
```

Day-to-day operations (backups, rotating keys, switching a source off, re-running a failed estimate) are in [docs/runbook.md](docs/runbook.md).

---

## Methodology (summary)

1. **Understand** the question: product, buyers (B2B or B2C), geographies, target year, currency.
2. **Map** it to industry codes with semantic search over about 13,000 codes. **A person confirms the codes.**
3. **Plan** the methods that the available data supports:
   - **Bottom-up:** buyers x adoption x spend.
   - **Top-down:** parent market x share.
   - **Supply-side:** producer revenue x product share.
   - **Trade-flow:** production + imports − exports.
   - **Published:** a report figure, adjusted for scope.
4. **Fetch** official statistics, recording each one as a fact with its source, period, licence and raw snapshot (SHA-256).
5. **Gather** web evidence safely. A figure is kept only if the number appears in a quoted sentence on the fetched page.
6. **Propose assumptions** as low, base and high ranges with a rationale and links to supporting facts. Unsupported ones are labelled, widened and capped.
7. **Calculate** with a deterministic formula registry, carrying ranges through every step. Currency conversion is an explicit, traced step.
8. **Triangulate and grade:** weight the methods by evidence tier. Tier D gets weight 0, and outliers more than 3x from the median are excluded. Grade the result from A to D, and flag divergence.
9. **Report:** the narrative may show only numbers tied to records. You can then narrow to **SAM** (segments) and **SOM** (horizon, share, conversion, revenue per customer).

The full method and a worked example are in [docs/sample_output_uk_coffee_shops.md](docs/sample_output_uk_coffee_shops.md). The design is in the [solution plan](docs/TAM%20estimation%20agent%20solution%20plan.md).

---

## Known limitations and potential improvements

| Limitation | Effect | Planned improvement |
| --- | --- | --- |
| **Accuracy is measured on a small set.** There are 13 benchmark cases with published figures, not yet reviewed by a second person; many results are graded D with wide ranges. | Ranges are honest but often wide. | Phase 2b: review 30+ cases, Monte Carlo ranges with calibration ([ADR 0015](docs/adr/0015-monte-carlo-ranges-and-calibration.md)), and better inputs (Census product lines, BLS Consumer Expenditure Survey, BEA input-output). |
| **Thin official data in some markets** (for example India private clinics). | The tool refuses rather than guessing. | Add national sources as they become available; a cross-country analogue method. |
| **Worldwide published figures are skipped** rather than scaled to the country. | Fewer cross-checks for niche markets. | A traced `geo_scale.v1` formula is designed and ready to build. |
| **Model variance.** The hosted nano model sometimes picks different industry codes between runs. | Results vary somewhat between runs. | A stronger model for code mapping only, and repeat-run benchmarking. |
| **The local CPU model is slow.** | Several minutes per model call without a hosted key. | Use a GPU or the pinned hosted nano model for non-confidential work. |
| **Local email and password sign-in only.** No MFA and no per-account lockout yet. | Fine for a pilot; not for production. | Microsoft Entra ID single sign-on (designed, [ADR 0013](docs/adr/0013-local-sign-in-before-entra.md)). |
| **No staging or production deployment yet.** | Runs locally. | Azure deployment ([infra/azure](infra/azure/README.md)), load test, then the security checklist sign-off. |
| **PDF export** needs the GTK/Pango runtime for WeasyPrint. | Hidden in the menu; Excel and PROV-JSON work. | Install the runtime on the server image. |
| **Excel add-in** tested on Excel desktop only. | Excel on the web is untested. | Run the full manual test script on the web. |
| **Sensitivity view** is not in the UI yet. | Sensitivity is computed by hand in the sample output. | A tornado chart from the existing ranges (Phase 2b, stage 2). |
| **MCP server** (use TamSquare from Copilot or Claude) is not started. | Not available. | Stretch phase: `estimate_tam`, `get_fact` and `list_sources` tools. |

The full status by phase is in [docs/build_plan.md](docs/build_plan.md).

---

## Documentation

| Document | Contents |
| --- | --- |
| [Walkthrough](docs/walkthrough.md) | Screen-by-screen tour with screenshots |
| [Sample output: UK coffee shops](docs/sample_output_uk_coffee_shops.md) | Methodology, calculations, sources, assumptions, sensitivity |
| [Solution plan](docs/TAM%20estimation%20agent%20solution%20plan.md) | Why and what: methods, sources, traceability, risks |
| [Architecture](docs/architecture.md) | Components, flows, technology stack, key decisions |
| [Accuracy plan](docs/accuracy_plan.md) | Benchmark, calibration and accuracy roadmap |
| [Evaluation comparison](docs/evaluation_copilot_comparison.md) | The evaluation questions with per-method results |
| [Database schema](docs/database_schema.md) | Tables, constraints, migration notes |
| [API contracts](docs/api_contracts.md) | REST endpoints, auth, roles, errors |
| [Security](docs/security.md) and [checklist status](docs/security_checklist_status.md) | Controls and evidence |
| [Runbook](docs/runbook.md) | Start-up, health checks, backups, key rotation |
| [Demo script](docs/demo_script.md) | A 25-minute demo of three contrasting markets |
| [Build plan](docs/build_plan.md) | Phases, gates, status |
| [Decision records](docs/adr/README.md) | Architecture decisions |

## Data use

TamSquare is built for non-commercial research and information use. Every figure keeps its source's attribution and licence text, which is shown in the app and in the exports. Rate limits are respected, and raw data is not republished. A commercial release would need to recheck the terms of a few sources (Adzuna, UN Comtrade, Eurostat, Tavily); see [docs/build_plan.md](docs/build_plan.md).

## Security

Secrets live only in `backend/.env` (git-ignored) locally. Never commit `.env` files. See [docs/security.md](docs/security.md).
