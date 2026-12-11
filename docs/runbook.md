# Operational runbook — TamSquare

Status: Draft · 11 Dec 2026 · Covers the local development stack, which is the only environment that exists today.

Related documents: `security.md` (§5 secrets, §10 audit, §13 hardening, §16 incident response), `architecture.md`, `api_contracts.md` (§5 sources, §9 health), `build_plan.md` (Phase 5), `security_review.md`.

## How to read this document

- Every `manage.py` command below was checked against its code, and its flags against `--help` output on 11 Dec 2026. The database and Docker commands marked **run** were run against the local Docker stack that day. Commands marked **not run** are read from code or are standard tooling that I did not execute.
- **Planned** means the infrastructure does not exist yet (Azure hosting, staging, Key Vault, Azure Blob, scheduled backups). `infra/azure/README.md` says Bicep templates are still to be written. Where a procedure depends on that, this document says so and does not invent commands.
- Paths: Docker commands run from the repository root. `manage.py` commands run from `backend/`, written the way `README.md` writes them (`py -3.12 -m uv run python manage.py ...`; on macOS or Linux write `uv run python manage.py ...`).
- All commands are written out in full. Where PowerShell and Bash differ, the PowerShell form is shown.
- `\password` in section 3.2 needs an interactive terminal: the `-T` flag used elsewhere must be left off there (it is).

## 1. Start the development stack

First time only (safe to re-run): `scripts\dev-setup.ps1` creates `backend/.env` with random secrets, starts Docker, installs dependencies, runs `setup_db_roles`, `migrate`, `sync_sources` and `load_taxonomy`, pulls the Ollama models and runs the local-service tests (`scripts/dev-setup.ps1`, steps 1 to 7).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev-setup.ps1
```

Then create a sign-in user (asks for a password of at least 12 characters), and optionally compute code embeddings (about an hour on CPU; safe to stop and re-run):

```powershell
cd backend
py -3.12 -m uv run python manage.py create_local_user --email you@company.com --name "Your Name" --role admin
py -3.12 -m uv run python manage.py embed_codes
```

Every day (five processes; Ollama must also be running):

```powershell
# 1. Services: Postgres (127.0.0.1:5433), Redis (6379), SearXNG (8888)
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env up -d

# 2. API (from backend/)
py -3.12 -m uv run uvicorn config.asgi:application --reload --port 8000

# 3. Worker (from backend/); --pool=solo is required on Windows
py -3.12 -m uv run celery -A config worker -Q fetch,agent,exports --pool=solo -l info

# 4. Web app (from frontend/): http://127.0.0.1:5173, proxies /api to :8000
npm run dev
```

Stop the services (keeps data) or wipe them:

```powershell
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env down       # keeps data
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env down -v    # DELETES the database, Redis data
```

`down -v` removes the `pgdata` and `redisdata` volumes. It does not remove `backend/var/storage` (snapshots and exports).

## 2. Health checks

| Check | Command | Healthy result |
| --- | --- | --- |
| API process is up | `Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health/live` | `200 {"status": "ok"}` (**run**) |
| API can reach Postgres and the cache (Redis) | `Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health/ready` | `200 {"status": "ok"}`; `503 {"status": "unavailable"}` when either fails, with the detail only in the API log (`health_not_ready`) (**run**, healthy case only) |
| Containers | `docker compose -f infra/docker-compose.dev.yml --env-file backend/.env ps` | postgres and redis `healthy`; searxng `Up` (SearXNG has no health check in the compose file) (**run**) |
| Postgres accepts TCP connections | `docker compose -f infra/docker-compose.dev.yml --env-file backend/.env exec -T postgres sh -c 'pg_isready -q -h 127.0.0.1 -U $POSTGRES_USER -d $POSTGRES_DB'` | exit code 0 (command taken from `scripts/dev-setup.ps1`) |
| Ollama and its models | `Invoke-RestMethod http://localhost:11434/api/tags` | lists `llama3.1:8b` and `nomic-embed-text` (the names in `OLLAMA_CHAT_MODEL`, `OLLAMA_EMBED_MODEL`) (**run**) |
| Django configuration | `py -3.12 -m uv run python manage.py check` (from `backend/`) | `System check identified no issues` (used by `dev-setup.ps1`, **not run** here) |
| Local services as the tests see them | `$env:TAMSQUARE_SERVICE_TESTS = "1"; py -3.12 -m uv run pytest` (from `backend/`) | passes (README, "Everyday commands") |
| Source health | Web app, **Sources** page: each source shows enabled state and last health check | admin only for changes |
| Worker is consuming | Worker console shows `celery@... ready.` and task lines for `agent.run_estimate` | The API gives no worker status; there is no worker health endpoint |

The health endpoints sit at the site root, not under `/api/v1`, so a load balancer can probe them (`api_contracts.md` §9). With `SECURE_SSL_REDIRECT` on (staging, production) a plain-HTTP probe is redirected; see `security_review.md`, open items.

## 3. Rotate keys and secrets

Rule (`security.md` §5): rotate at least every 6 months and at once on suspected exposure. Rotation is a configuration change, with no code change. Local secrets live in the git-ignored `backend/.env`. **Planned:** in Azure the values come from Key Vault as environment variables; there is no Key Vault integration to configure yet.

General procedure for any variable in `backend/.env`:

1. Create the new value at the provider (or generate a random one).
2. Edit `backend/.env`.
3. Restart every process that reads it: the API (`uvicorn`) and the Celery worker. Settings are read once at import time (`config/settings/base.py`, `environ.Env.read_env`), so a running process keeps the old value.
4. Revoke the old value at the provider.
5. Verify (see the table).

Generate a random value (same method as `scripts/dev-setup.ps1`, 32 bytes as hex):

```powershell
-join ((1..32) | ForEach-Object { '{0:x2}' -f (Get-Random -Maximum 256) })
```

`Get-Random` is not a cryptographic generator. For a real secret use `[System.Security.Cryptography.RandomNumberGenerator]` as `New-Secret` does in `scripts/dev-setup.ps1`, or the secret store's generator.

| Variable | Used for | Effect of rotating | Verify |
| --- | --- | --- | --- |
| `CENSUS_API_KEY`, `BEA_USER_ID`, `BLS_API_KEY`, `COMTRADE_SUBSCRIPTION_KEY`, `DATA_GOV_IN_API_KEY`, `COMPANIES_HOUSE_API_KEY`, `DATA_COMMONS_API_KEY`, `OPENALEX_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | Data-source connectors. The database stores only the variable **name** (`sources_datasource.api_key_env_var`), never the value | None for users. A source with a missing or wrong key fails with a clear message and the others still work | `py -3.12 -m uv run python manage.py fetch_series census_cbp --geo US --system naics_2022 --code 541940 --year 2023` (use the source you rotated; see `README.md` for more examples) |
| `SEC_USER_AGENT` | Contact address sent to SEC only | None | `manage.py fetch_series sec_edgar --geo US --entity 320193` |
| `OPENAI_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `TAVILY_API_KEY` | LLM gateway and web search | In-flight estimates may fail their current step; new ones use the new key. If `OPENAI_API_KEY` is empty the gateway falls back to Ollama (`base.py` comments) | No dedicated key-check command exists. Run one short estimate (section 5) and read the step statuses |
| `DJANGO_SECRET_KEY` | Django signing: the 5-minute signed download links for snapshots and exports; the salt for audit IP hashes (`AUDIT_IP_SALT` is derived from it) | Outstanding download links stop working. **Audit IP hashes written after the change cannot be matched to earlier ones.** In local development `JWT_SIGNING_KEY` defaults to this value, so all users are also signed out | Sign in again; download a snapshot from the fact drawer |
| `JWT_SIGNING_KEY` | Signs web and add-in access and refresh tokens (HS256). Required in production and staging, must differ from `DJANGO_SECRET_KEY`, at least 50 characters (`core/settings_checks.py`). It is **not listed in `backend/.env.example`**; locally it falls back to `DJANGO_SECRET_KEY` | Every web and add-in session ends; users sign in again. This is the fast way to revoke all sessions | Sign in; `GET /api/v1/auth/me` returns the user |
| `POSTGRES_APP_PASSWORD` and the password inside `DATABASE_URL` | Runtime database role `tamsquare_app` | See section 3.1 | `health/ready` returns 200 |
| `POSTGRES_PASSWORD` and the password inside `DATABASE_OWNER_URL` | Table-owner role: migrations, `setup_db_roles`, `prune_audit_events` | See section 3.2 | `manage.py setup_db_roles` (section 7) connects as the owner and succeeds only with the right password |
| `REDIS_PASSWORD` and the password inside `REDIS_URL` | Cache, Celery broker | See section 3.3 | `health/ready` returns 200 |
| `SEARXNG_SECRET` | SearXNG instance secret | Recreate the container | Section 2, container status |
| `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`, `ENTRA_CLIENT_SECRET` | **Planned.** Entra sign-in is not built (ADR 0013) | None | n/a |

Secrets must never appear in logs or committed files. After a suspected exposure, also follow `security.md` §16 (preserve logs and audit records, notify the project owner and the security contact within one business day).

### 3.1 Application database password

`setup_db_roles` takes the new password from `DATABASE_URL` when that URL connects as the application role, otherwise from `POSTGRES_APP_PASSWORD` (`setup_db_roles.py`). So set both to the same new value first.

```powershell
# 1. Edit backend/.env: POSTGRES_APP_PASSWORD=<new> and the password in DATABASE_URL=<new>
# 2. From backend/ (needs DATABASE_OWNER_URL): applies ALTER ROLE ... PASSWORD through the owner connection
py -3.12 -m uv run python manage.py setup_db_roles
# 3. Restart the API and the worker
```

### 3.2 Owner database password

`POSTGRES_PASSWORD` is only read by the Postgres image the first time the data volume is created, so editing `.env` alone does not change an existing database (standard behaviour of the official image; **not run**). Change the role inside Postgres, then update `.env`:

```powershell
# interactive prompt; the password is not sent in clear text (standard psql; not run)
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env exec postgres sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB -c \password'
# then edit POSTGRES_PASSWORD and DATABASE_OWNER_URL in backend/.env and restart the API and worker
```

### 3.3 Redis password

```powershell
# Edit REDIS_PASSWORD and REDIS_URL in backend/.env, then recreate the container (compose re-reads the command line; not run):
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env up -d redis
```

Queued Celery tasks live in Redis (`appendonly yes` keeps them on a restart of the same volume). Rotate when no estimate is running.

### 3.4 A user's password or role

```powershell
# from backend/; prompts for the password twice; TAMSQUARE_NEW_USER_PASSWORD may be set for scripts
py -3.12 -m uv run python manage.py create_local_user --email analyst@company.com --name "Name" --role analyst
# change name or role but keep the password
py -3.12 -m uv run python manage.py create_local_user --email analyst@company.com --role admin --keep-password
```

Always pass `--role`: its default is `viewer`, so omitting it on an existing admin demotes them. The command is audited (`user.created`, `user.updated`). It does not revoke the user's existing tokens; to end their sessions now, rotate `JWT_SIGNING_KEY` (affects everyone) or wait up to 8 hours for the refresh token to expire.

## 4. Disable (or re-enable) a data source

How the switch works (`apps/sources/tests/test_source_switch.py`, `views.py`, `ingest.py`, `agent/nodes/deps.py`, `sync_sources.py`):

- The switch is the `enabled` column on `sources_datasource`.
- A disabled source is **not planned for** (`deps.available_connectors()` removes it) and **cannot be ingested** (`ingest()` raises `DisabledSource`). Facts already in the ledger stay, and completed estimates do not change.
- `sync_sources` loads `backend/data/sources/data_sources.json` and updates every field **except** `enabled`, with one exception: a seed entry with `"enabled": false` is forced off on every sync, even if an admin turned it on.
- The shipped seed switches nothing off (`test_the_shipped_seed_switches_nothing_off`; 21 sources).

**Option A: from the web app (an admin, immediate, audited).** Sign in as an admin, open **Sources**, switch off the toggle labelled "Enable <source name>", and confirm the "Disable <source>?" dialog. The audit event is `source.disabled` (or `source.enabled`), with the old and new value, visible on **Admin > Audit**.

**Option B: from the API (same effect).** `PATCH /api/v1/sources/{slug}` with `{"enabled": false}`; admin only; cookie session with the `X-CSRFToken` header (`api_contracts.md` §5.1; `SourceDetailView`). The slugs are: `data_commons`, `census_cbp`, `census_econ`, `census_nonemployer`, `bea`, `bls`, `sec_edgar`, `eurostat`, `oecd`, `world_bank`, `ilostat`, `undata`, `comtrade`, `mospi`, `data_gov_in`, `companies_house`, `gleif`, `openalex`, `adzuna`, `web_search`, `published_research`.

**Option C: a blocking switch that survives re-seeding (for example a licence problem).** Add `"enabled": false` to the source's entry in `backend/data/sources/data_sources.json` (the `sync_sources` docstring also mentions an optional `disabled_reason`; no current entry uses it), then:

```powershell
# from backend/
py -3.12 -m uv run python manage.py sync_sources
```

Re-enable: use option A or B. Removing `"enabled": false` from the seed does **not** switch the source back on, because `sync_sources` leaves `enabled` alone.

Verify: the Sources page shows "Disabled" for the source; a new estimate no longer fetches from it; `manage.py fetch_series <slug> ...` fails (`DisabledSource`). The tests that prove the behaviour:

```powershell
# from backend/
py -3.12 -m uv run pytest apps/sources/tests/test_source_switch.py
```

If a source key is exposed, disable the source first, then rotate the key (section 3), then re-enable (`security.md` §16).

## 5. Re-run a failed estimate

A `failed` estimate can be retried from its page (**Retry**, next to the failure message) or with `POST /api/v1/estimates/{id}/retry` (`api_contracts.md` §4.7a). Only the creator or an admin can; a viewer or another analyst cannot. It works only while the estimate is `failed`, and at most `MAX_ESTIMATE_RETRIES` times per estimate (default 3): after that the API returns `409 retry_limit_reached` and the page says so. A retry keeps the estimate id, question, confidentiality and everything already stored.

`run_graph` itself still returns at once for `completed`, `failed` and `cancelled` estimates (`agent_run_skipped`, `apps/agent/tasks.py`). The retry goes through a separate task, `retry_estimate` (`retry_graph`), which the API queues after it has set the estimate back to `queued`, `parsing` or `running`. The worker log line `agent_retry` shows the mode it chose:

- `resume`: continued from the checkpoint taken before the step that failed. Earlier steps are not repeated.
- `continue`: the worker had been interrupted inside a step; continued from its checkpoint.
- `restart`: no usable checkpoint existed, so the graph started again from the first step. Facts already in the ledger are reused (they are keyed by a natural key), so nothing is duplicated.
- `waiting`: the estimate was at the code-confirmation step; it goes back to `awaiting_confirmation` (or on, if codes were already confirmed).

1. Find out why. Open the estimate in the web app: the failed callout shows the error code and the **Steps** list shows which step failed. The same detail is in `GET /api/v1/estimates/{id}`. For `internal_error` the cause is only in the worker log (`agent_step_error`, with the estimate id).
2. Fix the cause: a rate-limited or disabled source (section 4), a missing key (section 3), Ollama not running (section 2), and so on. A retry that fails for the same reason uses up one of the retries.
3. Click **Retry** (or call the endpoint; the audit log records `estimate.retried` with who did it and the previous error code). The page returns to the live progress view. A retry counts toward the 3 active estimates per user (see limits below), so a user at the limit gets `429 rate_limited`.

When the retries are used up, or the question itself must change, create a new estimate with the same question. The failed one stays as a record:

```powershell
# Web app: New estimate, paste the question (the form keeps a draft), choose the same confidentiality, send.

# CLI, synchronous, from backend/ (no worker needed; --auto-confirm accepts the proposed codes)
py -3.12 -m uv run python manage.py run_estimate "TAM for veterinary practice-management software in the US, 2026" --email you@company.com --confidentiality internal --auto-confirm
```

`run_estimate` creates the user as an analyst if the email is new (the account has no usable password; sign in as an admin to view it, because admins see every estimate). It prints the status, steps, codes, assumptions, method runs, results, the narrative and a lineage check, and exits non-zero if the estimate fails. The CLI has no retry for a `failed` estimate (`--resume` is for stuck ones, below); use the endpoint or the page.

**Stuck, not failed.** If the worker died mid-run and the estimate stays `queued`, `parsing` or `running`, resume from the last checkpoint. Stop the worker first so two processes do not run the same estimate:

```powershell
py -3.12 -m uv run python manage.py run_estimate --resume <estimate-id>
py -3.12 -m uv run python manage.py run_estimate --resume <estimate-id> --auto-confirm   # also accept codes if it is waiting at the code-confirmation step
```

A run that stopped inside a step continues from the last checkpoint without repeating earlier steps (`run_graph` docstring). Without `--auto-confirm`, an estimate waiting for codes is left waiting: confirm the codes in the web app (or `POST /api/v1/estimates/{id}/code-mappings/confirm`) and the estimate resumes. The worker is configured with `CELERY_TASK_ACKS_LATE`, so a task is redelivered after a worker restart; I did not test this.

Limits to remember:

- At most 3 active estimates per user (`MAX_ACTIVE_ESTIMATES_PER_USER`); the next create returns `429 rate_limited`. A stuck estimate keeps its slot until it is cancelled: use **Cancel estimate** on its page (allowed while `queued`, `parsing`, `awaiting_confirmation` or `running`).
- Creating estimates and retrying failed ones share one throttle: 30 per hour per user (`THROTTLE_ESTIMATE_CREATE`).
- On a laptop CPU without `OPENAI_API_KEY`, local `llama3.1:8b` is slow; a run can take a long time (`config/settings/local.py`). This is not a failure.

## 6. Backups and restore from backup

What must be backed up:

1. **The PostgreSQL database.** It holds the ledger, estimates, audit log and the LangGraph checkpoints.
2. **The object storage directory** (`backend/var/storage`, `STORAGE_LOCAL_ROOT`): raw source snapshots and export files. The database stores each snapshot's SHA-256 and storage key, not the file. A database restore without the files leaves facts whose snapshots cannot be downloaded.
3. `backend/.env` (secrets; keep in the secret store, never in the backup archive).

Redis holds only the cache, throttle counters, idempotency keys and queued tasks; it is not backed up.

**Planned:** scheduled backups, point-in-time recovery for managed PostgreSQL, Azure Blob versioning, and a restore drill in staging. None exists yet; `build_plan.md` Phase 5 task 4 ("backups verified") is open. The procedure below is the manual local one.

### 6.1 Take a backup

Dump inside the container, then copy the file out. Do not redirect `pg_dump` output with `>` in Windows PowerShell 5.1: it re-encodes the binary stream and corrupts the file.

```powershell
New-Item -ItemType Directory -Force backups | Out-Null
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env exec -T postgres sh -c 'pg_dump -U $POSTGRES_USER -d $POSTGRES_DB -Fc -f /tmp/tamsquare.dump'
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env cp postgres:/tmp/tamsquare.dump backups/tamsquare-2026-12-11.dump
# the snapshot and export files (standard PowerShell; not from the repo)
Compress-Archive -Path backend\var\storage -DestinationPath backups\storage-2026-12-11.zip
```

**Run** on 11 Dec 2026 against the local stack (PostgreSQL 16.15): `pg_dump -Fc` completed (a custom-format archive of about 57 MB), `pg_restore --list` read it, and `docker compose cp` copied it out. `Compress-Archive` was not run. `backups/` is not git-ignored in `.gitignore`; keep dumps out of the repository (they contain the whole database).

### 6.2 Restore into a new database and check it

Restore into a **new** database first, never over the live one.

```powershell
# host to container: not run (the reverse direction, container to host, was)
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env cp backups/tamsquare-2026-12-11.dump postgres:/tmp/tamsquare.dump
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env exec -T postgres sh -c 'createdb -U $POSTGRES_USER tamsquare_restored'
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env exec -T postgres sh -c 'pg_restore -U $POSTGRES_USER -d tamsquare_restored --no-owner --exit-on-error /tmp/tamsquare.dump'
```

In Windows PowerShell 5.1, leave `$POSTGRES_USER` unquoted inside the single-quoted `sh -c` string: embedded double quotes are stripped before they reach `sh`. In Bash you may write `"$POSTGRES_USER"`. The commands in this form were run from Bash on 11 Dec 2026; a schema-only variant of the `pg_dump` command in 6.1 was also run from PowerShell.

**Run** on 11 Dec 2026 (into a scratch database that was then dropped): the restore exited 0, the audit table and the 45 applied migrations were present, and the application role's grants came back with the data: `tamsquare_app` has `INSERT` but not `UPDATE` on `audit_auditevent`. `pg_restore` printed no errors with `--exit-on-error`.

Check the grants on any database you restored:

```powershell
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env exec -T postgres psql -U tamsquare -d tamsquare_restored -tAc "select has_table_privilege('tamsquare_app','audit_auditevent','UPDATE'), has_table_privilege('tamsquare_app','audit_auditevent','INSERT')"
# expected: f|t
```

(`tamsquare` is the default `POSTGRES_USER`/`POSTGRES_DB` in `backend/.env.example`; use your own values.)

To switch the application to the restored database: stop the API and worker, change the database name in `DATABASE_URL` and `DATABASE_OWNER_URL` in `backend/.env` to `tamsquare_restored`, start them, and check `health/ready`. Keep the old database until you have verified the restore; drop it afterwards with `dropdb`. Renaming databases was not tried.

Restoring into a brand-new Postgres server: roles are **not** part of the dump. Create the application role before the restore or the `GRANT` statements fail under `--exit-on-error`. On a fresh Docker volume with `POSTGRES_APP_PASSWORD` set, `infra/postgres/init/02-app-role.sh` creates it. Otherwise create the empty database, run `manage.py setup_db_roles` (it tolerates a missing audit table), restore, then run `setup_db_roles` again (**not run** in that order).

### 6.3 After a restore: verify the data

```powershell
# from backend/
py -3.12 -m uv run python manage.py check
py -3.12 -m uv run python manage.py setup_db_roles
py -3.12 -m uv run python manage.py build_demo_tam --offline
```

- `setup_db_roles` re-applies the grants (it is idempotent).
- `build_demo_tam --offline` uses cached facts only, recomputes a two-method US estimate and exits non-zero if lineage verification finds a gap. It writes a new demo estimate (owner `demo-gate@tamsquare.local`), so run it on a restored copy, not as a routine check. It needs the `census_cbp` and `census_econ` facts to be present.
- In the web app, open any estimate, open a fact in the drawer and use **Download snapshot**. The backend re-verifies the SHA-256 on each download and returns an internal error if the file differs from the recorded hash (`SnapshotDownloadView`). This proves the storage directory matches the database.

## 7. Database roles (`setup_db_roles`, `DATABASE_OWNER_URL`)

Two roles use the database (`infra/postgres/app_role.sql`, `security.md` §10 and §13):

| Role | Connection variable | Rights | Used by |
| --- | --- | --- | --- |
| Owner (`POSTGRES_USER`) | `DATABASE_OWNER_URL` (the `owner` connection alias) | Owns every table; runs DDL | `migrate --database owner`, `setup_db_roles`, `prune_audit_events`, tests |
| Application role (`POSTGRES_APP_USER`, default `tamsquare_app`) | `DATABASE_URL` (the `default` alias) | Read and write on application tables; **`SELECT` and `INSERT` only** on `audit_auditevent`; no DDL | The API and the Celery worker |

Without `DATABASE_OWNER_URL` everything runs as `DATABASE_URL` and that URL must then be the owner. Give `DATABASE_OWNER_URL` only to the migration and retention jobs, never to the web app in production.

```powershell
# from backend/. Idempotent. Run after every migrate.
py -3.12 -m uv run python manage.py setup_db_roles
py -3.12 -m uv run python manage.py setup_db_roles --database owner     # name the owner alias explicitly (the default when DATABASE_OWNER_URL is set)
```

What it does: creates the role if missing (a plain login role: no superuser, createdb, createrole, replication or bypassrls; it refuses a role that has any of these, or is a member of the owner), sets its password, grants connect and usage, revokes `CREATE` on the schema, grants table and sequence rights, sets default privileges for tables the owner creates later, and narrows `audit_auditevent` to `SELECT`, `INSERT`. It fails with a clear message if the connection already logs in as the application role ("run this as the table owner") or if there is no password in `DATABASE_URL` or `POSTGRES_APP_PASSWORD`.

The order `scripts/dev-setup.ps1` uses when `DATABASE_OWNER_URL` is set (the first run is needed because a data migration in `accounts` writes through the application role):

```powershell
# from backend/
py -3.12 -m uv run python manage.py setup_db_roles
py -3.12 -m uv run python manage.py migrate --noinput --database owner
py -3.12 -m uv run python manage.py setup_db_roles
```

On a fresh Docker volume the role is created at first start by `infra/postgres/init/02-app-role.sh` (when `POSTGRES_APP_PASSWORD` is set). On an existing volume run `setup_db_roles`.

Check the role (the SQL was run on 11 Dec 2026; expected `f|t`):

```powershell
docker compose -f infra/docker-compose.dev.yml --env-file backend/.env exec -T postgres psql -U tamsquare -d tamsquare -tAc "select has_table_privilege('tamsquare_app','audit_auditevent','UPDATE'), has_table_privilege('tamsquare_app','audit_auditevent','INSERT')"
```

Tests for these controls: `apps/audit/tests/test_db_controls.py`.

**Planned (Azure):** production must set `DATABASE_URL` to the application role and hand the owner URL only to the migration and prune jobs (`security_review.md`, open items). Production and staging settings force `sslmode=require` on every connection alias.

## 8. Schedule `prune_audit_events`

The audit table is append-only. The only way rows leave it is this command, which deletes events older than `AUDIT_RETENTION_DAYS` (default and minimum **730**) on the owner connection, inside a transaction that sets `tamsquare.audit_prune = 'on'`. The database trigger refuses younger rows, and the command refuses a setting below 730. It records an `audit.pruned` event when it deletes anything.

```powershell
# from backend/. Count first; nothing is deleted.
py -3.12 -m uv run python manage.py prune_audit_events --dry-run
# Delete. Needs DATABASE_OWNER_URL in the job's environment (the application role has no DELETE).
py -3.12 -m uv run python manage.py prune_audit_events
# Optional: name a connection alias explicitly
py -3.12 -m uv run python manage.py prune_audit_events --database owner
```

Expected output: `Would delete N audit events older than 730 days.` or `Deleted N audit events older than 730 days.`

Run it **daily** (`security.md` §10). The repository ships no scheduler (no Celery beat, no cron file, no CI schedule for it), so the schedule is yours to create:

- **Local Windows machine (example only, not from the repo, not run):** a Task Scheduler job that runs `py -3.12 -m uv run python manage.py prune_audit_events` with the working directory set to `backend\`, daily, as a user whose environment has `DATABASE_OWNER_URL` (it reads `backend/.env`).
- **Azure: planned.** A scheduled job (for example a container job or Function) with the owner URL from Key Vault and nobody else holding it. Nothing exists yet.

If the command raises `CommandError: AUDIT_RETENTION_DAYS=... is shorter than the 730 days the database trigger allows`, the setting was lowered; raise it. Note that `AUDIT_RETENTION_DAYS` is read with `getattr(settings, ...)`, and no settings file defines it, so the default of 730 applies unless you add the setting.

## 9. Migrations as a release step

Not an automated release yet. For a manual deployment, from `backend/`:

```powershell
py -3.12 -m uv run python manage.py setup_db_roles
py -3.12 -m uv run python manage.py migrate --noinput --database owner
py -3.12 -m uv run python manage.py setup_db_roles
py -3.12 -m uv run python manage.py sync_sources
py -3.12 -m uv run python manage.py check
```

Take a backup (section 6.1) before migrating. **Planned:** running migrations as a pipeline step to staging and production, with the Bicep templates in `infra/azure/`.

## 10. Incident quick reference

1. Contain: disable the affected source (section 4) or rotate `JWT_SIGNING_KEY` to end all sessions (section 3).
2. Rotate the exposed key (section 3).
3. Preserve logs and the audit table (do not run `prune_audit_events` during an investigation).
4. Notify the project owner and the company security contact within one business day (`security.md` §16).
5. Write a blameless review and add fixes to `build_plan.md`.

## 11. Known gaps in this runbook

- No staging or production environment exists, so there is no deployment, rollback or Azure procedure.
- No automated backup, no tested restore of the object storage directory, and no restore drill beyond the local scratch-database check in section 6.
- No worker health endpoint and no per-key validity check command.
- `JWT_SIGNING_KEY` is required in production but missing from `backend/.env.example`.
- `AUDIT_RETENTION_DAYS` has no entry in any settings file or `.env.example`.
