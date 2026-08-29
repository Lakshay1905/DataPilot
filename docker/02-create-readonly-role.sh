#!/bin/bash
# ============================================================
# DataPilot :: Docker init step — create the read-only role.
#
# Runs automatically by the postgres image's docker-entrypoint (any
# executable .sh file in /docker-entrypoint-initdb.d/ is run as-is, with
# the container's environment already available — that's how
# DB_READONLY_PASSWORD reaches this script without hardcoding it into
# the image).
#
# Must run BEFORE 05-readonly-grants.sql, which grants privileges to
# this role — enforced by filename ordering (02 before 05).
# ============================================================
set -euo pipefail

: "${DB_READONLY_PASSWORD:?DB_READONLY_PASSWORD must be set (see docker-compose.yml)}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE USER datapilot_readonly WITH PASSWORD '${DB_READONLY_PASSWORD}';
EOSQL
