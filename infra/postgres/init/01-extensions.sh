#!/bin/sh
# Runs once, when the Docker volume is first created.
# Extensions go into template1 as well, so test databases created by
# pytest-django inherit them. Django migrations still run
# CREATE EXTENSION IF NOT EXISTS (database_schema.md §6), so staging and
# production do not depend on this file.
set -e

for db in template1 "$POSTGRES_DB"; do
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" <<-EOSQL
    CREATE EXTENSION IF NOT EXISTS vector;
    CREATE EXTENSION IF NOT EXISTS citext;
EOSQL
done
