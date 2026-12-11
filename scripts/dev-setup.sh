#!/usr/bin/env bash
# Local development setup for TamSquare on macOS, Linux or Git Bash. Safe to re-run.
# Mirrors scripts/dev-setup.ps1: runs migrate, sync_sources and (if the taxonomy CSVs exist)
# load_taxonomy, all idempotent. Prints, but does not run, create_local_user and embed_codes.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
ENV_FILE="$BACKEND/.env"
COMPOSE="$ROOT/infra/docker-compose.dev.yml"

step() { printf '\n==> %s\n' "$1"; }
secret() { python3 -c "import secrets,sys; print(secrets.token_hex(int(sys.argv[1])))" "${1:-32}"; }

step "Checking prerequisites"
python3 --version
node --version
docker info --format 'Docker {{.ServerVersion}}'
ollama --version
command -v uv >/dev/null || python3 -m pip install --user --upgrade uv

if [[ -f "$ENV_FILE" ]]; then
  step "backend/.env exists; keeping it"
else
  step "Creating backend/.env with random secrets"
  PG="$(secret 24)"; RD="$(secret 24)"; APP="$(secret 24)"
  while IFS= read -r line || [[ -n "$line" ]]; do
    case "$line" in
      POSTGRES_PASSWORD=*) echo "POSTGRES_PASSWORD=$PG" ;;
      REDIS_PASSWORD=*)    echo "REDIS_PASSWORD=$RD" ;;
      POSTGRES_APP_PASSWORD=*) echo "POSTGRES_APP_PASSWORD=$APP" ;;
      *=__GENERATE__)      echo "${line%%=*}=$(secret 32)" ;;
      *) line="${line//__POSTGRES_PASSWORD__/$PG}"; line="${line//__POSTGRES_APP_PASSWORD__/$APP}"; echo "${line//__REDIS_PASSWORD__/$RD}" ;;
    esac
  done < "$BACKEND/.env.example" > "$ENV_FILE"
  chmod 600 "$ENV_FILE"
fi
mkdir -p "$BACKEND/var/storage"

env_value() { grep -E "^$1=" "$ENV_FILE" | head -n1 | cut -d= -f2-; }

step "Starting Postgres (pgvector), Redis and SearXNG in Docker"
docker compose -f "$COMPOSE" --env-file "$ENV_FILE" up -d --wait

step "Installing backend dependencies (uv sync)"
(cd "$BACKEND" && uv sync)

if [[ -f "$FRONTEND/package.json" ]]; then
  step "Installing frontend dependencies (npm)"
  (cd "$FRONTEND" && if [[ -f package-lock.json ]]; then npm ci; else npm install; fi)
fi

# `up --wait` waits for the health check, but on first start Postgres runs its init scripts on
# a socket-only server; checking over TCP makes sure the real server is up.
step "Waiting for Postgres to accept connections"
pg_ready=""
for _ in $(seq 1 30); do
  # shellcheck disable=SC2016  # expanded inside the container, not here
  if docker compose -f "$COMPOSE" --env-file "$ENV_FILE" exec -T postgres \
      sh -c 'pg_isready -q -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' >/dev/null 2>&1; then
    pg_ready=1
    break
  fi
  sleep 2
done
if [[ -z "$pg_ready" ]]; then
  echo "Postgres did not accept connections within 60 seconds (docker compose logs postgres)." >&2
  exit 1
fi

step "Migrating the database and loading reference data"
(
  cd "$BACKEND"
  if [[ -n "$(env_value DATABASE_OWNER_URL)" ]]; then
    # DATABASE_URL is the least-privilege app role (no DDL): create it first, migrate as the
    # owner, then re-apply grants so tables created by the migrations are covered.
    uv run python manage.py setup_db_roles
    uv run python manage.py migrate --noinput --database owner
    uv run python manage.py setup_db_roles
  else
    uv run python manage.py migrate --noinput
  fi
  uv run python manage.py sync_sources
  if compgen -G "data/taxonomy/*/codes.csv" >/dev/null; then
    uv run python manage.py load_taxonomy
  else
    echo "  No data/taxonomy/*/codes.csv found; skipping load_taxonomy."
    echo "  Run: uv run python manage.py fetch_taxonomy, then load_taxonomy."
  fi
)

step "Checking Ollama models"
for model in "$(env_value OLLAMA_CHAT_MODEL)" "$(env_value OLLAMA_EMBED_MODEL)"; do
  if ollama list | awk 'NR>1 {sub(/:latest$/, "", $1); print $1}' | grep -qx "${model%:latest}"; then
    echo "  $model present"
  else
    ollama pull "$model"
  fi
done

step "Verifying (Django check + local service tests)"
(cd "$BACKEND" && uv run python manage.py check && TAMSQUARE_SERVICE_TESTS=1 uv run pytest -q)

cat <<'EOF'

TamSquare local setup complete.
Next steps (from backend/):
  Create your sign-in user (asks for a password, at least 12 characters):
    uv run python manage.py create_local_user --email you@company.com --name "Your Name" --role admin
  Embed industry codes for search (slow on CPU, about an hour; safe to stop and re-run):
    uv run python manage.py embed_codes
EOF
