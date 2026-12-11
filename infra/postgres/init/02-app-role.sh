#!/bin/sh
# Runs once, when the Docker volume is first created: creates the least-privilege application
# role (infra/postgres/app_role.sql) before any migration, so the owner's default privileges
# cover every table the migrations create.
#
# Needs, from infra/docker-compose.dev.yml:
#   environment: POSTGRES_APP_USER, POSTGRES_APP_PASSWORD
#   volumes:     ./postgres/app_role.sql:/tamsquare/app_role.sql:ro
# When either is missing it does nothing; `python manage.py setup_db_roles` (run by
# scripts/dev-setup.ps1 on every run) applies the same file to an existing database.
#
# The Postgres entrypoint sources this file (it is not executable), so it must not `exit`.
set -e

app_role_sql=/tamsquare/app_role.sql
if [ -n "${POSTGRES_APP_PASSWORD:-}" ] && [ -f "$app_role_sql" ]; then
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v app_role="${POSTGRES_APP_USER:-tamsquare_app}" \
    -v app_password="$POSTGRES_APP_PASSWORD" <<-EOSQL
	SELECT set_config('tamsquare.app_role', :'app_role', false),
	       set_config('tamsquare.app_password', :'app_password', false) \g /dev/null
	\i $app_role_sql
EOSQL
else
  echo "02-app-role: POSTGRES_APP_PASSWORD or $app_role_sql not provided; run setup_db_roles"
fi
