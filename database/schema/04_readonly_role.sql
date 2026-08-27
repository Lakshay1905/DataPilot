-- ============================================================
-- DataPilot :: Read-only role for AI-generated SQL
-- The application NEVER lets LLM-generated SQL run under
-- datapilot_app (the ETL/owner role). It always runs under
-- datapilot_readonly, which physically cannot write.
-- ============================================================

GRANT USAGE ON SCHEMA public TO datapilot_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO datapilot_readonly;

-- Make sure any tables/views created later are also readable
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO datapilot_readonly;

-- Defense in depth: explicitly revoke write privileges even though
-- SELECT-only grants above never included them.
REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER
  ON ALL TABLES IN SCHEMA public FROM datapilot_readonly;

-- Cap how long any single statement from this role may run, and how
-- long it may sit idle inside an open transaction. Belt-and-suspenders
-- alongside the app-level statement_timeout set on the connection.
--
-- NOTE: ALTER ROLE ... SET requires CREATEROLE/superuser. If this script
-- is run as datapilot_app (the DB owner, not superuser) these two
-- statements will fail with "permission denied to alter role" — that's
-- expected. scripts/setup_db.sh runs them separately as the postgres
-- superuser. They are non-fatal if skipped; the app also sets
-- statement_timeout at the connection level (see database/connection).
ALTER ROLE datapilot_readonly SET statement_timeout = '10s';
ALTER ROLE datapilot_readonly SET idle_in_transaction_session_timeout = '5s';
