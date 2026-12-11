# Database Schema — TamSquare

Status: Draft for approval · Version 0.2 · 10 Dec 2026

Database: PostgreSQL 16 with the `pgvector` extension. Locally it runs in Docker from the `pgvector/pgvector:pg16` image (see `file_structure.md` §1). Django models map one-to-one to the tables below; table names use the Django `app_label_model` default unless noted.

Related documents: `architecture.md` (§2 record types), `api_contracts.md`, `security.md`.

---

## 1. Conventions

| Topic | Rule |
| --- | --- |
| Primary keys | `UUID` (v4) for every table exposed through the API (estimates, facts, assumptions, exports, reports). `BIGINT` identity for internal lookup tables. |
| Timestamps | `created_at`, `updated_at` as `timestamptz`, UTC, on every table, except the append-only tables: `audit_auditevent` uses `occurred_at` and has no `updated_at`; `estimates_estimateevent` has `created_at` only. |
| Numeric values | `NUMERIC(30, 6)` for statistical values; never floating point. Currency as ISO 4217 `VARCHAR(3)` with CHECK `^[A-Z]{3}$` (NULL allowed where the column is nullable). |
| Hashes | SHA-256 stored as lower-case hex in `VARCHAR(64)` with CHECK `^[0-9a-f]{64}$` (`snapshot_sha256_hex`, `fact_natural_key_hex`). Audit `ip_hash` has its own CHECK. |
| Geography | ISO 3166-1 alpha-2 (`US`, `IN`), ISO 3166-2 for sub-national (`US-CA`), `WLD` for world, `EU27` for EU aggregate. |
| Enums | PostgreSQL `TEXT` with `CHECK` constraints (Django `TextChoices`); easier to migrate than native enum types. |
| Soft delete | Not used for ledger data. Facts are superseded, never deleted. Estimates can be archived (`archived_at`). |
| Ownership | `created_by` → `accounts_user.id` on user-created records; `ON DELETE PROTECT`. |
| JSON | `JSONB` only for genuinely variable data (raw request params, method-specific parameters). Never for data that needs constraints. |

---

## 2. Enumerations

| Enum | Values |
| --- | --- |
| `Tier` | `A` official statistics · `B` regulatory filings · `C` company/vendor pages and large-firm reports with disclosed method · `D` press, analyst summaries, large-firm figures without traceable method |
| `Grade` | `A`, `B`, `C`, `D` |
| `Measure` | `TAM`, `SAM`, `SOM` |
| `Method` | `bottom_up`, `top_down`, `supply_side`, `trade_flow`, `published` |
| `Route` | `top_down`, `bottom_up` (SAM/SOM calculation routes) |
| `EstimateStatus` | `queued`, `parsing`, `awaiting_confirmation`, `running`, `completed`, `failed`, `cancelled` |
| `StepName` | `parse_question`, `map_codes`, `await_confirmation`, `plan_methods`, `fetch_official`, `gather_evidence`, `propose_assumptions`, `calculate`, `triangulate_and_grade`, `write_report` |
| `StepStatus` | `pending`, `running`, `succeeded`, `failed`, `skipped` |
| `ExtractionMethod` | `api_field`, `quoted_text`, `manual_entry` |
| `FactUnit` | `count`, `money`, `percent`, `ratio`, `persons`, `quantity` |
| `FactStatus` | `active`, `superseded`, `rejected` |
| `AssumptionOrigin` | `default`, `agent`, `user` |
| `Confidentiality` | `public`, `internal`, `confidential` |
| `ExportFormat` | `xlsx`, `pdf`, `prov_json` |
| `ExportStatus` | `queued`, `running`, `ready`, `failed`, `expired` |
| `Role` (Django group) | `viewer`, `analyst`, `admin` |

---

## 3. Tables by app

### 3.1 `accounts`

**`accounts_user`** (custom user model, set before the first migration)

| Column | Type | Constraints |
| --- | --- | --- |
| id | UUID | PK |
| email | CITEXT | UNIQUE, NOT NULL |
| display_name | VARCHAR(200) | NOT NULL |
| entra_object_id | UUID | UNIQUE, NULL (filled on first SSO sign-in) |
| is_active | BOOLEAN | NOT NULL, default true |
| is_staff | BOOLEAN | NOT NULL, default false (Django admin access) |
| last_login | timestamptz | NULL |
| created_at, updated_at | timestamptz | NOT NULL |

Roles use Django `auth_group` (`viewer`, `analyst`, `admin`) through the standard `accounts_user_groups` join table. No passwords are stored for SSO users (`set_unusable_password()`).

---

### 3.2 `taxonomy`

**`taxonomy_classificationsystem`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | BIGINT | PK |
| slug | VARCHAR(40) | UNIQUE (`naics_2022`, `nace_r2_1`, `nic_2008`, `isic_r4`, `hs_2022`, `uk_sic_2007`) |
| name | VARCHAR(200) | NOT NULL |
| version | VARCHAR(20) | NOT NULL |
| source_url | VARCHAR(2048) | NOT NULL |

**`taxonomy_industrycode`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | BIGINT | PK |
| system_id | BIGINT | FK → classificationsystem, NOT NULL |
| code | VARCHAR(20) | NOT NULL |
| title | VARCHAR(500) | NOT NULL |
| description | TEXT | NOT NULL, default '' |
| level | SMALLINT | NOT NULL, CHECK (level BETWEEN 1 AND 8) |
| parent_id | BIGINT | FK → self, NULL |
| embedding | VECTOR(768) | NULL (filled by embedding job using Ollama `nomic-embed-text`) |

- UNIQUE (`system_id`, `code`)
- INDEX (`parent_id`)
- HNSW index on `embedding` with `vector_cosine_ops`

**`taxonomy_codeconcordance`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | BIGINT | PK |
| from_code_id | BIGINT | FK → industrycode, NOT NULL |
| to_code_id | BIGINT | FK → industrycode, NOT NULL |
| relation | VARCHAR(20) | CHECK IN (`exact`, `partial`) |
| weight | NUMERIC(7,6) | NULL, CHECK (weight > 0 AND weight <= 1) — share of from_code mapped to to_code when known |
| source_url | VARCHAR(2048) | NOT NULL |

- UNIQUE (`from_code_id`, `to_code_id`)
- CHECK (`from_code_id <> to_code_id`)

---

### 3.3 `sources`

**`sources_datasource`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | BIGINT | PK |
| slug | VARCHAR(50) | UNIQUE (`census_cbp`, `bea`, `ilostat`, `web_search`, `published_research`, …) |
| name | VARCHAR(200) | NOT NULL |
| publisher | VARCHAR(200) | NOT NULL |
| default_tier | Tier | NOT NULL |
| licence_name | VARCHAR(200) | NOT NULL |
| licence_url | VARCHAR(2048) | NULL |
| attribution_text | VARCHAR(500) | NOT NULL, default '' |
| base_url | VARCHAR(2048) | NOT NULL |
| api_key_env_var | VARCHAR(100) | NULL — name of the environment variable holding the key; the key itself is never stored in the database |
| rate_limit_per_second | NUMERIC(8,3) | NULL |
| rate_limit_per_day | INTEGER | NULL |
| enabled | BOOLEAN | NOT NULL, default true |
| last_health_check_at | timestamptz | NULL |
| last_health_status | VARCHAR(20) | NULL, CHECK IN (`ok`, `degraded`, `down`) |

**`sources_dataset`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | BIGINT | PK |
| source_id | BIGINT | FK → datasource, NOT NULL |
| external_id | VARCHAR(200) | NOT NULL (e.g. `cbp/2023`, `GDPbyIndustry`, `DF_SBS`) |
| title | VARCHAR(500) | NOT NULL |
| frequency | VARCHAR(10) | CHECK IN (`A`, `Q`, `M`, `irregular`) |
| latest_period | VARCHAR(20) | NULL |
| latest_release_date | DATE | NULL |
| checked_at | timestamptz | NULL |

- UNIQUE (`source_id`, `external_id`)

**`sources_rawsnapshot`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | UUID | PK |
| source_id | BIGINT | FK → datasource, NOT NULL |
| dataset_id | BIGINT | FK → dataset, NULL |
| request_url_redacted | VARCHAR(4096) | NOT NULL — API keys stripped before saving |
| request_params | JSONB | NOT NULL, default '{}' — redacted |
| http_status | SMALLINT | NOT NULL |
| content_type | VARCHAR(100) | NOT NULL |
| content_sha256 | VARCHAR(64) | NOT NULL; CHECK `snapshot_sha256_hex` (lower-case hex) |
| byte_size | BIGINT | NOT NULL, CHECK (byte_size >= 0) |
| storage_key | VARCHAR(500) | NOT NULL — object storage path |
| retrieved_at | timestamptz | NOT NULL |

- UNIQUE (`source_id`, `content_sha256`) — identical responses stored once
- INDEX (`source_id`, `retrieved_at` DESC)

---

### 3.4 `ledger`

**`ledger_publishedreport`** — large-firm and other published research

| Column | Type | Constraints |
| --- | --- | --- |
| id | UUID | PK |
| publisher | VARCHAR(200) | NOT NULL (e.g. McKinsey & Company) |
| title | VARCHAR(500) | NOT NULL |
| publication_date | DATE | NULL |
| url | VARCHAR(2048) | NOT NULL |
| method_disclosed | BOOLEAN | NOT NULL — drives tier C (true) or D (false) |
| method_notes | TEXT | NOT NULL, default '' |
| created_by_id | UUID | FK → user, NULL (NULL when found by the agent) |

- UNIQUE (`url`)

**`ledger_fact`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | UUID | PK |
| natural_key_sha256 | VARCHAR(64) | UNIQUE; CHECK `fact_natural_key_hex` — hash of source, dataset, series, geography, industry code, period, measure label, snapshot or quote; prevents duplicates |
| label | VARCHAR(300) | NOT NULL (e.g. "Establishments, NAICS 541940") |
| value | NUMERIC(30,6) | NOT NULL |
| unit | FactUnit | NOT NULL |
| currency | VARCHAR(3) | NULL; CHECK (unit <> 'money' OR currency IS NOT NULL); CHECK `fact_currency_iso` |
| price_basis | VARCHAR(20) | NULL, CHECK IN (`nominal`, `real`) |
| period_label | VARCHAR(20) | NOT NULL (`2023`, `2025Q2`, `2026-03`) |
| period_start | DATE | NOT NULL |
| period_end | DATE | NOT NULL; CHECK (period_end >= period_start) |
| geography | VARCHAR(10) | NOT NULL |
| industry_code_id | BIGINT | FK → industrycode, NULL |
| source_id | BIGINT | FK → datasource, NOT NULL |
| dataset_id | BIGINT | FK → dataset, NULL |
| series_id | VARCHAR(200) | NOT NULL, default '' |
| snapshot_id | UUID | FK → rawsnapshot, NULL |
| report_id | UUID | FK → publishedreport, NULL |
| extraction_method | ExtractionMethod | NOT NULL |
| extraction_path | VARCHAR(500) | NULL — JSON pointer or SDMX key into the snapshot |
| quote | TEXT | NULL — exact source sentence |
| page_ref | VARCHAR(50) | NULL — page or exhibit number |
| source_url | VARCHAR(2048) | NOT NULL — human-facing page to open |
| tier | Tier | NOT NULL |
| release_date | DATE | NULL |
| retrieved_at | timestamptz | NOT NULL |
| status | FactStatus | NOT NULL, default `active` |
| superseded_by_id | UUID | FK → self, NULL |
| created_by_id | UUID | FK → user, NULL |

Constraints:

- CHECK (`extraction_method <> 'api_field'` OR (`snapshot_id IS NOT NULL` AND `extraction_path IS NOT NULL`))
- CHECK (`extraction_method <> 'quoted_text'` OR (`quote IS NOT NULL` AND length(quote) > 0))
- CHECK (`extraction_method <> 'manual_entry'` OR `created_by_id IS NOT NULL`)
- CHECK (`report_id IS NULL` OR `tier IN ('C','D')`)
- CHECK (`status <> 'superseded'` OR `superseded_by_id IS NOT NULL`)

Indexes:

- (`industry_code_id`, `geography`, `period_end` DESC) WHERE status = 'active' — cache lookups
- (`source_id`, `dataset_id`, `series_id`)
- (`report_id`)

**`ledger_assumption`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | UUID | PK |
| estimate_id | UUID | FK → estimates_estimate, NOT NULL, ON DELETE CASCADE |
| key | VARCHAR(100) | NOT NULL (e.g. `adoption_rate`) |
| label | VARCHAR(300) | NOT NULL |
| unit | FactUnit | NOT NULL |
| currency | VARCHAR(3) | NULL; CHECK as on fact; CHECK `assumption_currency_iso` |
| value_low | NUMERIC(30,6) | NOT NULL |
| value_base | NUMERIC(30,6) | NOT NULL |
| value_high | NUMERIC(30,6) | NOT NULL |
| rationale | TEXT | NOT NULL |
| origin | AssumptionOrigin | NOT NULL |
| version | INTEGER | NOT NULL, default 1 — optimistic concurrency |
| updated_by_id | UUID | FK → user, NULL |

- CHECK (`value_low <= value_base AND value_base <= value_high`)
- CHECK (`unit <> 'percent'` OR (`value_low >= 0 AND value_high <= 100`))
- UNIQUE (`estimate_id`, `key`)

**`ledger_assumption_supporting_facts`** (M2M): `assumption_id` UUID FK, `fact_id` UUID FK; UNIQUE pair.

**`ledger_assumptionhistory`** — every change to an assumption

| Column | Type | Constraints |
| --- | --- | --- |
| id | BIGINT | PK |
| assumption_id | UUID | FK → assumption, NOT NULL |
| version | INTEGER | NOT NULL |
| value_low, value_base, value_high | NUMERIC(30,6) | NOT NULL |
| rationale | TEXT | NOT NULL |
| changed_by_id | UUID | FK → user, NULL |
| changed_at | timestamptz | NOT NULL |

- UNIQUE (`assumption_id`, `version`)

---

### 3.5 `estimates`

**`estimates_estimate`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | UUID | PK |
| question | TEXT | NOT NULL, CHECK (length BETWEEN 10 AND 2000) |
| spec | JSONB | NULL until parsed; validated against `MarketSpec` schema (see `api_contracts.md` §4.2) |
| status | EstimateStatus | NOT NULL, default `queued` |
| confidentiality | Confidentiality | NOT NULL, default `internal` |
| target_year | SMALLINT | NULL, CHECK (target_year BETWEEN 2000 AND 2100) |
| currency | VARCHAR(3) | NOT NULL, default `USD`; CHECK `estimate_currency_iso` |
| current_revision | INTEGER | NOT NULL, default 0 |
| error_code | VARCHAR(50) | NULL |
| created_by_id | UUID | FK → user, NOT NULL |
| completed_at | timestamptz | NULL |
| archived_at | timestamptz | NULL |
| langgraph_thread_id | VARCHAR(100) | UNIQUE, NULL |

- INDEX (`created_by_id`, `created_at` DESC)
- INDEX (`status`) WHERE status IN ('queued','parsing','running')
- CHECK (`status <> 'failed'` OR `error_code IS NOT NULL`)
- CHECK (`status <> 'completed'` OR `completed_at IS NOT NULL`)

**`estimates_estimateevent`** — persisted progress events (SSE; the `id` is the `Last-Event-ID`). No `updated_at`.

| Column | Type | Constraints |
| --- | --- | --- |
| id | BIGSERIAL | PK (also the SSE event id) |
| estimate_id | UUID | FK, NOT NULL, ON DELETE CASCADE |
| event_type | VARCHAR(40) | NOT NULL |
| data | JSONB | NOT NULL, default `{}` |
| created_at | timestamptz | NOT NULL |

- INDEX (`estimate_id`, `id`)

**`estimates_estimatestep`** — drives progress events

| Column | Type | Constraints |
| --- | --- | --- |
| id | BIGINT | PK |
| estimate_id | UUID | FK, NOT NULL, ON DELETE CASCADE |
| step | StepName | NOT NULL |
| attempt | SMALLINT | NOT NULL, default 1 |
| status | StepStatus | NOT NULL |
| started_at, finished_at | timestamptz | NULL |
| detail | JSONB | NOT NULL, default '{}' — counts, source slugs; never secrets or raw prompts |

- UNIQUE (`estimate_id`, `step`, `attempt`)

**`estimates_codemapping`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | UUID | PK (exposed through the API) |
| estimate_id | UUID | FK, NOT NULL, ON DELETE CASCADE |
| industry_code_id | BIGINT | FK → industrycode, NOT NULL |
| geography | VARCHAR(10) | NOT NULL |
| confidence | NUMERIC(4,3) | NOT NULL, CHECK (0–1) |
| is_niche | BOOLEAN | NOT NULL, default false — the market is a niche inside the code, so a niche share applies |
| niche_share_assumption_id | UUID | FK → assumption, NULL — set when the market is a niche inside the code |
| proposed_by | VARCHAR(10) | CHECK IN (`agent`, `user`) |
| confirmed | BOOLEAN | NOT NULL, default false |
| confirmed_by_id | UUID | FK → user, NULL |

- UNIQUE (`estimate_id`, `industry_code_id`, `geography`)
- CHECK (`confirmed = false` OR `confirmed_by_id IS NOT NULL`)

**`estimates_samsegment`** — SAM filters

| Column | Type | Constraints |
| --- | --- | --- |
| id | BIGINT | PK |
| estimate_id | UUID | FK, NOT NULL, ON DELETE CASCADE |
| dimension | VARCHAR(30) | CHECK IN (`geography`, `size_class`, `industry_code`, `channel`, `custom`) |
| values | JSONB | NOT NULL — list of selected values |
| share_assumption_id | UUID | FK → assumption, NULL — used by the top-down SAM route |

- UNIQUE (`estimate_id`, `dimension`)

**`estimates_somsetting`** — one per estimate

| Column | Type | Constraints |
| --- | --- | --- |
| estimate_id | UUID | PK, FK → estimate, ON DELETE CASCADE |
| horizon_years | SMALLINT | NOT NULL, CHECK (horizon_years BETWEEN 1 AND 10), default 3 |
| share_assumption_id | UUID | FK → assumption, NULL (top-down route) |
| conversion_assumption_id | UUID | FK → assumption, NULL (bottom-up route) |
| revenue_per_customer_assumption_id | UUID | FK → assumption, NULL (bottom-up route) |

**`estimates_methodrun`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | UUID | PK |
| estimate_id | UUID | FK, NOT NULL, ON DELETE CASCADE |
| revision | INTEGER | NOT NULL |
| measure | Measure | NOT NULL |
| method | Method | NOT NULL |
| route | Route | NULL; CHECK (measure = 'TAM' OR route IS NOT NULL) |
| formula_id | VARCHAR(50) | NOT NULL (`bottom_up.v1`) |
| status | VARCHAR(20) | CHECK IN (`succeeded`, `insufficient_data`, `failed`) |
| value_low, value_base, value_high | NUMERIC(30,6) | All NULL, or all set with low ≤ base ≤ high (`methodrun_range_ordered`); NULL unless `status = 'succeeded'` (`methodrun_values_only_when_succeeded`); `succeeded` requires values |
| weight | NUMERIC(6,5) | NULL, CHECK (weight BETWEEN 0 AND 1) |
| grade | Grade | NULL |
| output_node_id | UUID | FK → calcnode, NULL |
| notes | TEXT | NOT NULL, default '' |

- UNIQUE (`estimate_id`, `revision`, `measure`, `method`, `route`) — `route` normalised to '' for TAM via a generated column in the unique index
- CHECK (`status <> 'succeeded'` OR `value_base IS NOT NULL`)

**`estimates_calcnode`** — derived values (lineage graph)

| Column | Type | Constraints |
| --- | --- | --- |
| id | UUID | PK |
| estimate_id | UUID | FK, NOT NULL, ON DELETE CASCADE |
| revision | INTEGER | NOT NULL |
| key | VARCHAR(100) | NOT NULL (`us.bottom_up.eligible_clinics`) |
| label | VARCHAR(300) | NOT NULL |
| formula_id | VARCHAR(50) | NOT NULL |
| expression | VARCHAR(500) | NOT NULL — human-readable (`clinics × adoption_rate`) |
| unit | FactUnit | NOT NULL |
| currency | VARCHAR(3) | NULL; CHECK `calcnode_currency_iso` |
| value_low, value_base, value_high | NUMERIC(30,6) | NOT NULL; CHECK low ≤ base ≤ high |

- UNIQUE (`estimate_id`, `revision`, `key`)

**`estimates_calcinput`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | BIGINT | PK |
| node_id | UUID | FK → calcnode, NOT NULL, ON DELETE CASCADE |
| role | VARCHAR(50) | NOT NULL (`multiplicand`, `share`, `price`) |
| fact_id | UUID | FK → fact, NULL, ON DELETE PROTECT |
| assumption_id | UUID | FK → assumption, NULL |
| assumption_version | INTEGER | NULL — version used in this revision |
| input_node_id | UUID | FK → calcnode, NULL |

- CHECK (exactly one of `fact_id`, `assumption_id`, `input_node_id` is NOT NULL)
- CHECK (`assumption_id IS NULL` OR `assumption_version IS NOT NULL`)
- CHECK (`input_node_id IS NULL` OR `input_node_id <> node_id`)
- Cycle prevention enforced in the service layer (nodes are created in topological order within one transaction).

**`estimates_estimateresult`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | UUID | PK |
| estimate_id | UUID | FK, NOT NULL, ON DELETE CASCADE |
| revision | INTEGER | NOT NULL |
| measure | Measure | NOT NULL |
| value_low, value_base, value_high | NUMERIC(30,6) | NOT NULL; CHECK low ≤ base ≤ high |
| currency | VARCHAR(3) | NOT NULL; CHECK `estimateresult_currency_iso` |
| grade | Grade | NOT NULL |
| horizon_years | SMALLINT | NULL; CHECK (measure <> 'SOM' OR horizon_years IS NOT NULL) |
| divergence_flag | BOOLEAN | NOT NULL, default false |
| divergence_driver | VARCHAR(300) | NULL |
| created_at | timestamptz | NOT NULL |

- UNIQUE (`estimate_id`, `revision`, `measure`)

**`estimates_narrative`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | UUID | PK |
| estimate_id | UUID | FK, NOT NULL, ON DELETE CASCADE |
| revision | INTEGER | NOT NULL |
| template_text | TEXT | NOT NULL — contains `{{fact:…}}` style placeholders |
| validated | BOOLEAN | NOT NULL |
| stale | BOOLEAN | NOT NULL, default false |
| model_name | VARCHAR(100) | NOT NULL — which LLM wrote it |

- UNIQUE (`estimate_id`, `revision`)
- CHECK (`validated = true`) — only validated narratives are stored

---

### 3.6 `exports`

**`exports_exportfile`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | UUID | PK |
| estimate_id | UUID | FK, NOT NULL |
| revision | INTEGER | NOT NULL |
| format | ExportFormat | NOT NULL |
| status | ExportStatus | NOT NULL |
| storage_key | VARCHAR(500) | NULL; CHECK (status <> 'ready' OR storage_key IS NOT NULL) |
| byte_size | BIGINT | NULL |
| requested_by_id | UUID | FK → user, NOT NULL |
| expires_at | timestamptz | NOT NULL |

- INDEX (`estimate_id`, `created_at` DESC)

---

### 3.7 `templates_app`

**`templates_app_industrytemplate`** — reusable market setups (app label is `templates_app` because `templates` clashes with Django's template folder convention)

| Column | Type | Constraints |
| --- | --- | --- |
| id | UUID | PK |
| name | VARCHAR(200) | UNIQUE |
| description | TEXT | NOT NULL, default '' |
| code_ids | BIGINT[] | NOT NULL — industry codes |
| methods | VARCHAR(20)[] | NOT NULL |
| default_assumptions | JSONB | NOT NULL — keys, ranges, rationale |
| source_estimate_id | UUID | FK → estimate, NULL, ON DELETE SET NULL |
| created_by_id | UUID | FK → user, NOT NULL |
| is_active | BOOLEAN | NOT NULL, default true |

---

### 3.8 `audit`

**`audit_auditevent`** — append-only

| Column | Type | Constraints |
| --- | --- | --- |
| id | BIGINT | PK |
| occurred_at | timestamptz | NOT NULL, default now() |
| actor_id | UUID | FK → user, NULL (NULL for system jobs) |
| action | VARCHAR(60) | NOT NULL (`estimate.created`, `estimate.retried`, `assumption.updated`, `export.downloaded`, `source.disabled`, `auth.login`) |
| object_type | VARCHAR(60) | NOT NULL |
| object_id | VARCHAR(64) | NOT NULL |
| request_id | UUID | NULL |
| ip_hash | VARCHAR(64) | NULL; CHECK `audit_ip_hash_sha256_hex` (`^[0-9a-f]{64}$`) — salted SHA-256 (HMAC), not the raw IP |
| data | JSONB | NOT NULL, default '{}' — changed fields only; never tokens, keys or prompts |

- INDEX (`object_type`, `object_id`, `occurred_at` DESC)
- INDEX (`actor_id`, `occurred_at` DESC)
- Append-only, enforced twice: (1) the runtime role `tamsquare_app` (`infra/postgres/app_role.sql`, applied by `manage.py setup_db_roles`; audit migration 0003 re-applies the revoke) has only `SELECT, INSERT` on this table and no DDL rights; (2) a trigger (audit migration 0002) blocks `UPDATE` and `TRUNCATE` for every role, the owner included, and allows `DELETE` only for rows older than 730 days inside a transaction that sets `tamsquare.audit_prune = 'on'`. That is the retention job `manage.py prune_audit_events`, which runs as the owner role.

---

### 3.9 `evaluation`

**`evaluation_benchmarkcase`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | BIGINT | PK |
| name | VARCHAR(200) | UNIQUE |
| question | TEXT | NOT NULL |
| expected_low, expected_high | NUMERIC(30,6) | NOT NULL; CHECK low ≤ high |
| currency | VARCHAR(3) | NOT NULL |
| reference_title | VARCHAR(500) | NOT NULL |
| reference_url | VARCHAR(2048) | NOT NULL |

**`evaluation_benchmarkrun`**

| Column | Type | Constraints |
| --- | --- | --- |
| id | BIGINT | PK |
| case_id | BIGINT | FK, NOT NULL |
| estimate_id | UUID | FK, NOT NULL |
| git_commit | CHAR(40) | NOT NULL |
| within_range | BOOLEAN | NOT NULL |
| log_error | NUMERIC(10,6) | NULL — log10(estimate base / reference midpoint) |
| run_at | timestamptz | NOT NULL |

---

### 3.10 LangGraph checkpoints

LangGraph's PostgreSQL checkpointer manages its own tables (prefixed `langgraph_`) in a separate schema `agent_state`. They are not exposed through the API and are pruned 30 days after an estimate completes.

---

## 4. Relationships (summary)

```
user ─┬─< estimate ─┬─< estimatestep
      │             ├─< codemapping >── industrycode ─< codeconcordance
      │             ├─< assumption ─< assumptionhistory
      │             │        └─<>─ fact (supporting facts)
      │             ├─< samsegment, ── somsetting
      │             ├─< methodrun ── calcnode ─< calcinput ─> fact | assumption | calcnode
      │             ├─< estimateresult
      │             ├─< narrative
      │             └─< exportfile
      └─< publishedreport ─< fact >── datasource ─< dataset
                                 └── rawsnapshot
```

Facts are shared across estimates (a cached Census figure is reused); assumptions, calc nodes and results belong to one estimate.

---

## 5. Business rules enforced in the database

| Rule | Mechanism |
| --- | --- |
| A number fetched by API must point to its raw response and the path inside it | CHECK on `ledger_fact` |
| A web or report number must carry its quote | CHECK on `ledger_fact` |
| Large-firm report figures are tier C or D only | CHECK on `ledger_fact` |
| A calc input refers to exactly one source record | CHECK on `estimates_calcinput` |
| Ranges are ordered (low ≤ base ≤ high) | CHECK on assumption, method run, calc node, result |
| One result per measure per revision | UNIQUE on `estimates_estimateresult` |
| No duplicate facts | UNIQUE `natural_key_sha256` |
| Facts used in a calculation cannot be deleted | `ON DELETE PROTECT` from `calcinput.fact_id` |
| Audit log cannot be changed | Runtime role has `SELECT`/`INSERT` only (`app_role.sql`) plus an append-only trigger; deletion only through `prune_audit_events` as the owner |
| Currency codes and hashes have the right shape | CHECKs `*_currency_iso`, `snapshot_sha256_hex`, `fact_natural_key_hex`, `audit_ip_hash_sha256_hex` |
| Confirmed code mappings record who confirmed | CHECK on `estimates_codemapping` |

Rules that need application logic (service layer, covered by tests): DAG has no cycles; tier D facts never move a central value; narrative placeholders resolve to the same revision.

---

## 6. Migration notes and risks

1. **Custom user model first.** `accounts_user` must exist in the first migration; changing it later is costly.
2. **pgvector** requires `CREATE EXTENSION vector` (a migration with `RunSQL`). The local Docker image `pgvector/pgvector:pg16` ships the extension. Azure Database for PostgreSQL supports it as an allow-listed extension; confirm on the target server before staging.
3. **CITEXT** requires `CREATE EXTENSION citext`.
4. **Embedding dimension** is fixed at 768, matching Ollama `nomic-embed-text`. Changing the embedding model to a different dimension needs a new column, a backfill and an index rebuild; do it as a three-step migration, not in place.
5. **Taxonomy and concordance loads** are data migrations from versioned CSV files in `backend/data/taxonomy/`; they are idempotent (upsert on natural keys).
6. **Revision growth.** Each assumption edit creates calc nodes and results for a new revision. A nightly job keeps the latest 20 revisions per estimate plus any revision referenced by an export.
7. **Snapshot retention.** Raw snapshots referenced by a fact are kept as long as the fact exists. Unreferenced snapshots are removed after 90 days (proposal; confirm in Phase 0).
8. **Circular app references.** `ledger_assumption` points to `estimates_estimate`, and `estimates` tables point to `ledger_fact` and `ledger_assumption`. Use string model references (`"estimates.Estimate"`) and let `makemigrations` split the initial migrations; check the generated order before the first commit. In code, the import rule in `file_structure.md` §2 still applies: services import models, models never import services.
9. Back up the database before every migration in staging and production; run migrations in a release step, not on web start-up.
10. **Database roles.** The owner/migrator role (`POSTGRES_USER`; `DATABASE_OWNER_URL`) owns all tables and runs `migrate --database owner`, `setup_db_roles` and `prune_audit_events`. The runtime role `tamsquare_app` (`DATABASE_URL`) gets `SELECT/INSERT/UPDATE/DELETE` on application tables and `USAGE/SELECT` on sequences through grants plus `ALTER DEFAULT PRIVILEGES`, has no `CREATE` on the schema, and has `SELECT/INSERT` only on `audit_auditevent`. If `DATABASE_OWNER_URL` is unset, a single `DATABASE_URL` is used for everything (CI). Give `DATABASE_OWNER_URL` only to the migration and retention jobs, never to the web app or workers.
