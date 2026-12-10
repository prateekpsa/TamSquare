# TamSquare

TamSquare sizes any market (TAM, SAM and SOM) by running several estimation methods over free
official data and published research, and ties every number in its output to a recorded
source. The AI plans and explains; numbers come only from data connectors, cited web evidence
and a deterministic calculator.

**Status:** Phase 0 (confirm and document). The project skeleton and local environment are set
up; business code starts in Phase 1 after the documents are approved.

## Documents

| Document | Contents |
| --- | --- |
| [Solution plan](docs/TAM%20estimation%20agent%20solution%20plan.md) | Why and what: methods, sources, traceability, risks |
| [Architecture](docs/architecture.md) | Components, flows, technology stack, key decisions |
| [Database schema](docs/database_schema.md) | Tables, constraints, migration notes |
| [API contracts](docs/api_contracts.md) | REST endpoints, auth, roles, errors |
| [Security](docs/security.md) | Controls and release checklist |
| [File structure](docs/file_structure.md) | Repository layout and layering rules |
| [Build plan](docs/build_plan.md) | Phases, gates, definition of done |
| [Decision records](docs/adr/README.md) | Decisions made after the architecture draft |

## Repository layout

```
backend/    Django API, Celery workers, LangGraph agent, MCP server (Python 3.12, uv)
frontend/   Web chat app (React 19, TypeScript, Vite, Tailwind CSS)
addin/      Excel add-in (Phase 4)
infra/      Docker Compose for local services, SearXNG config, Azure templates (Phase 5)
scripts/    Setup and code-generation scripts
docs/       Design documents
```

## Local development (Windows)

### Prerequisites

| Tool | Version | Notes |
| --- | --- | --- |
| Python | 3.12 | via the `py` launcher |
| uv | latest | installed by the setup script if missing (`py -3.12 -m uv`) |
| Node.js | 24 | npm 11 |
| Docker Desktop | running | Postgres, Redis, SearXNG |
| Ollama | running | native install; models pulled by the setup script |

### One-command setup

```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev-setup.ps1
```

On macOS or Linux, run `scripts/dev-setup.sh` instead; it does the same steps.

The script is safe to re-run. It:

1. Creates `backend/.env` from `backend/.env.example` with random secrets (only if it does not exist).
2. Starts the Docker services, all bound to `127.0.0.1`:

   | Service | Address | Image |
   | --- | --- | --- |
   | PostgreSQL 16 + pgvector, citext | `127.0.0.1:5433` | `pgvector/pgvector:pg16` |
   | Redis 7 | `127.0.0.1:6379` | `redis:7-alpine` |
   | SearXNG | `http://127.0.0.1:8888` | `searxng/searxng` |

   Postgres uses port **5433** so it does not clash with other local Postgres servers on 5432.
3. Installs backend dependencies (`uv sync`, into `backend/.venv`) and frontend dependencies (`npm ci`).
4. Waits for Postgres to accept connections, then runs `migrate`, `sync_sources` and, if the
   taxonomy CSVs exist, `load_taxonomy` (all idempotent; see below).
5. Pulls the Ollama models named in `backend/.env`: `llama3.1:8b` (chat and extraction) and
   `nomic-embed-text` (768-dimension embeddings). Ollama stays on `localhost:11434`.
6. Runs Django's system check and the local-service tests.

It does not create a user or compute embeddings; it prints those commands at the end.

### Backend: first run

Run these from `backend/`, in order. On macOS or Linux, write `uv run` instead of
`py -3.12 -m uv run`. The setup script already does steps 1, 2 and the `load_taxonomy` part of
step 4; re-running them is harmless.

```powershell
# 1. Database tables
py -3.12 -m uv run python manage.py migrate

# 2. Data-source catalogue (loads backend/data/sources/data_sources.json; updates by slug)
py -3.12 -m uv run python manage.py sync_sources

# 3. Your sign-in user (asks for a password, at least 12 characters)
py -3.12 -m uv run python manage.py create_local_user --email you@company.com --name "Your Name" --role admin

# 4. Industry classifications
py -3.12 -m uv run python manage.py fetch_taxonomy             # downloads official code lists, rebuilds the CSVs
py -3.12 -m uv run python manage.py fetch_taxonomy --offline   # or: rebuild from cached raw files only
py -3.12 -m uv run python manage.py load_taxonomy
py -3.12 -m uv run python manage.py embed_codes                # slow; see below

# 5. Fetch a series by hand (records facts in the ledger)
py -3.12 -m uv run python manage.py fetch_series census_cbp --geo US --system naics_2022 --code 541940 --year 2023
py -3.12 -m uv run python manage.py fetch_series world_bank --geo IN --measure gdp --measure population
py -3.12 -m uv run python manage.py fetch_series sec_edgar --geo US --entity 320193

# 6. Phase 1 gate: two-method US TAM with lineage check
py -3.12 -m uv run python manage.py build_demo_tam             # fetches any missing facts
py -3.12 -m uv run python manage.py build_demo_tam --offline   # cached facts only
```

Notes:

- **Sign-in** is local email and password for now; Microsoft Entra ID comes later
  ([AD-13](docs/adr/0013-local-sign-in-before-entra.md)). Re-running `create_local_user` with
  the same email updates the name, role and password (`--keep-password` keeps the password).
- **`embed_codes`** uses the local Ollama `nomic-embed-text` model. On CPU it takes roughly an
  hour for the ~13,000 codes. You can stop it and run it again: it only embeds codes that have
  no embedding yet. Until it finishes, industry search falls back to keyword matching.
- **Source keys** go in `backend/.env` (free registration). A source without its key fails
  with a clear message; the others still work.

  | Source slug | Needs |
  | --- | --- |
  | `census_cbp`, `census_econ`, `census_nonemployer` | `CENSUS_API_KEY` |
  | `bea` | `BEA_USER_ID` |
  | `data_commons` | `DATA_COMMONS_API_KEY` |
  | `sec_edgar` | `SEC_USER_AGENT`, for example `TamSquare/0.1 you@company.com` (a contact email; sent only to SEC) |
  | `world_bank`, `mospi` | nothing |

- **`build_demo_tam`** prints every fact, assumption and method result and exits non-zero if
  lineage verification finds a gap. It needs the `census_cbp` and `census_econ` facts, so a
  first run without `--offline` needs `CENSUS_API_KEY`.

### Everyday commands

```powershell
# Services
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env up -d
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env down      # keeps data
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env down -v   # deletes data

# Backend (from backend/)
py -3.12 -m uv run uvicorn config.asgi:application --reload --port 8000
py -3.12 -m uv run celery -A config worker -Q fetch,agent,exports --pool=solo -l info
py -3.12 -m uv run pytest                                   # unit tests
$env:TAMSQUARE_SERVICE_TESTS = "1"; py -3.12 -m uv run pytest   # plus local service checks
py -3.12 -m uv run ruff check . ; py -3.12 -m uv run ruff format . ; py -3.12 -m uv run mypy .

# Frontend (from frontend/)
npm run dev          # http://127.0.0.1:5173, proxies /api to :8000
npm run lint ; npm run typecheck ; npm test ; npm run build
```

Tip: add `%APPDATA%\Python\Python312\Scripts` to your user `PATH` to call `uv` directly.

### Tests

`pytest` (from `backend/`) needs no keys and no network for the data connectors: it replays
recorded API responses (VCR cassettes in `backend/apps/sources/tests/cassettes/`).
`VCR_RECORD_MODE` defaults to `none`, so a request with no recording fails instead of reaching
the internet.

To re-record a connector against the live API, put real keys in `backend/.env`, delete that
connector's cassette, then run:

```powershell
$env:VCR_RECORD_MODE = "once"; py -3.12 -m uv run pytest apps/sources/tests/test_connectors.py
Remove-Item Env:VCR_RECORD_MODE
```

Keys are filtered out of recorded URLs and headers, and secret values are scrubbed from
response bodies; still check the cassette diff before committing it.

Checks against the local Docker services and Ollama run only when `TAMSQUARE_SERVICE_TESTS=1`
is set (see Everyday commands).

### Known set-up gaps

- **PDF export (Phase 3):** WeasyPrint needs the Pango/GTK runtime on Windows. Install it before
  Phase 3 (for example MSYS2's `mingw-w64-x86_64-pango`, then add its `bin` folder to `PATH`).
  Everything else works without it.
- **Playwright browsers (Phase 3):** run `npx playwright install chromium` in `frontend/`.
- **Pre-commit hooks:** `.pre-commit-config.yaml` is ready; install with
  `cd backend; py -3.12 -m uv run pre-commit install` (gitleaks, ruff, private-key check).

## Security

Secrets live only in `backend/.env` (git-ignored) locally and in a secret store elsewhere. Never
commit `.env` files. See [docs/security.md](docs/security.md).

## Changelog

### 0.1.0 — 10 Dec 2026

- Phase 0 skeleton: repository layout, Docker services, Django settings skeleton (no apps),
  frontend shell, CI workflows, data-source seed file, evaluation set template.
