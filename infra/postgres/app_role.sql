-- Least-privilege runtime role for TamSquare (database_schema.md §3.8, security.md §10, §13).
--
-- Two roles use the database:
--   * owner / migrator: owns every table, runs `migrate --database owner` and the audit
--     retention job (prune_audit_events). This is POSTGRES_USER locally.
--   * application role (default `tamsquare_app`): used by the web app and Celery workers.
--     It can read and write application tables but has no DDL rights, and on
--     audit_auditevent it has SELECT and INSERT only (no UPDATE, DELETE or TRUNCATE).
--     The append-only trigger (audit migration 0002) stays as a second line of defence.
--
-- Run as the owner role, connected to the application database. Idempotent: safe to re-run
-- after every deploy. The role name and password are read from two settings so this file
-- works from psql and from Django (`python manage.py setup_db_roles`); nothing secret is
-- stored here.
--
--   psql "$DATABASE_OWNER_URL" -v ON_ERROR_STOP=1 \
--     -v app_role="$POSTGRES_APP_USER" -v app_password="$POSTGRES_APP_PASSWORD" <<'EOSQL'
--   SELECT set_config('tamsquare.app_role', :'app_role', false),
--          set_config('tamsquare.app_password', :'app_password', false) \g /dev/null
--   \i infra/postgres/app_role.sql
--   EOSQL
--
-- An empty password leaves the role's LOGIN attribute and password unchanged (a new role is
-- then NOLOGIN; the tests use this).

DO $app_role$
DECLARE
  app_role   text := current_setting('tamsquare.app_role', true);
  app_pass   text := current_setting('tamsquare.app_password', true);
  owner_role text := current_user;
BEGIN
  IF coalesce(app_role, '') = '' THEN
    RAISE EXCEPTION 'set tamsquare.app_role to the application role name first';
  END IF;
  IF app_role = owner_role THEN
    RAISE EXCEPTION 'the application role (%) must differ from the owner role', app_role;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = app_role) THEN
    -- New roles default to NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS.
    EXECUTE format('CREATE ROLE %I', app_role);
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname = app_role
      AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
  ) THEN
    RAISE EXCEPTION 'role % has elevated attributes; it must be a plain login role', app_role;
  END IF;
  IF pg_has_role(app_role, owner_role, 'MEMBER') THEN
    RAISE EXCEPTION 'role % is a member of the owner role %; revoke that membership',
      app_role, owner_role;
  END IF;
  IF coalesce(app_pass, '') <> '' THEN
    EXECUTE format('ALTER ROLE %I WITH LOGIN PASSWORD %L', app_role, app_pass);
  END IF;

  -- Connect and use the schema; no CREATE (no DDL at runtime).
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), app_role);
  EXECUTE format('GRANT USAGE ON SCHEMA public TO %I', app_role);
  EXECUTE format('REVOKE CREATE ON SCHEMA public FROM %I', app_role);

  -- Existing tables and sequences.
  EXECUTE format(
    'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO %I', app_role);
  EXECUTE format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO %I', app_role);

  -- Tables and sequences that later migrations create as the owner.
  EXECUTE format(
    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public '
    'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I', owner_role, app_role);
  EXECUTE format(
    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public '
    'GRANT USAGE, SELECT ON SEQUENCES TO %I', owner_role, app_role);

  -- The audit log is append-only for the application. Audit migration 0003 repeats this
  -- when the table is created after the role.
  IF to_regclass('public.audit_auditevent') IS NOT NULL THEN
    EXECUTE format('REVOKE ALL ON public.audit_auditevent FROM %I', app_role);
    EXECUTE format('GRANT SELECT, INSERT ON public.audit_auditevent TO %I', app_role);
  END IF;
END
$app_role$;
