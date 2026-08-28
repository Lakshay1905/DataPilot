# #!/usr/bin/env bash
# # ============================================================
# # DataPilot :: One-shot database setup.
# #
# # Idempotent-ish end-to-end setup: installs PostgreSQL (if missing),
# # creates the datapilot database + app/readonly roles, downloads and
# # loads the Northwind dataset, applies indexes/views, and grants the
# # read-only role. Safe to re-run (uses IF NOT EXISTS / OR REPLACE
# # where possible; DROPs and recreates the database itself on request).
# #
# # Usage:
# #   ./scripts/setup_db.sh            # set up (skips DB creation if it exists)
# #   RESET_DB=1 ./scripts/setup_db.sh # drop and recreate the database from scratch
# # ============================================================
# set -euo pipefail

# PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# cd "$PROJECT_ROOT"

# DB_NAME="${DB_NAME:-datapilot}"
# DB_APP_USER="${DB_APP_USER:-datapilot_app}"
# DB_APP_PASSWORD="${DB_APP_PASSWORD:-datapilot_app_pw}"
# DB_RO_USER="${DB_READONLY_USER:-datapilot_readonly}"
# DB_RO_PASSWORD="${DB_READONLY_PASSWORD:-datapilot_ro_pw}"

# NORTHWIND_SQL_URL="https://raw.githubusercontent.com/pthom/northwind_psql/master/northwind.sql"
# RAW_SQL_PATH="data/raw/northwind.sql"

# echo "==> [1/7] Ensuring PostgreSQL is installed and running"
# if ! command -v psql >/dev/null 2>&1; then
#   apt-get update -qq
#   apt-get install -y -qq postgresql postgresql-contrib
# fi
# #service postgresql start || true
# sleep 1

# echo "==> [2/7] Creating roles (idempotent)"
# su - postgres -c "psql -tAc \"SELECT 1 FROM pg_roles WHERE rolname='${DB_APP_USER}'\"" | grep -q 1 || \
#   su - postgres -c "psql -c \"CREATE USER ${DB_APP_USER} WITH PASSWORD '${DB_APP_PASSWORD}';\""
# su - postgres -c "psql -tAc \"SELECT 1 FROM pg_roles WHERE rolname='${DB_RO_USER}'\"" | grep -q 1 || \
#   su - postgres -c "psql -c \"CREATE USER ${DB_RO_USER} WITH PASSWORD '${DB_RO_PASSWORD}';\""

# echo "==> [3/7] Creating database (${DB_NAME})"
# if [[ "${RESET_DB:-0}" == "1" ]]; then
#   su - postgres -c "psql -c \"DROP DATABASE IF EXISTS ${DB_NAME};\""
# fi
# su - postgres -c "psql -tAc \"SELECT 1 FROM pg_database WHERE datname='${DB_NAME}'\"" | grep -q 1 || {
#   su - postgres -c "psql -c \"CREATE DATABASE ${DB_NAME};\""
#   su - postgres -c "psql -c \"GRANT ALL PRIVILEGES ON DATABASE ${DB_NAME} TO ${DB_APP_USER};\""
#   su - postgres -c "psql -c \"ALTER DATABASE ${DB_NAME} OWNER TO ${DB_APP_USER};\""
# }

# echo "==> [4/7] Fetching Northwind dataset (if not already present)"
# mkdir -p data/raw
# if [[ ! -s "$RAW_SQL_PATH" ]]; then
#   curl -sf "$NORTHWIND_SQL_URL" -o "$RAW_SQL_PATH"
# fi

# echo "==> [5/7] Loading schema + data"
# TABLE_COUNT=$(PGPASSWORD="$DB_APP_PASSWORD" psql -h localhost -U "$DB_APP_USER" -d "$DB_NAME" -tAc \
#   "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public' AND table_name='orders';")
# if [[ "$TABLE_COUNT" == "0" ]]; then
#   PGPASSWORD="$DB_APP_PASSWORD" psql -h localhost -U "$DB_APP_USER" -d "$DB_NAME" -f "$RAW_SQL_PATH" -q
# else
#   echo "    (orders table already present, skipping raw load — use RESET_DB=1 to force reload)"
# fi

# echo "==> [6/7] Applying indexes, analytical views and read-only grants"
# PGPASSWORD="$DB_APP_PASSWORD" psql -h localhost -U "$DB_APP_USER" -d "$DB_NAME" -f database/schema/02_indexes.sql -q
# PGPASSWORD="$DB_APP_PASSWORD" psql -h localhost -U "$DB_APP_USER" -d "$DB_NAME" -f database/schema/03_views.sql -q
# PGPASSWORD="$DB_APP_PASSWORD" psql -h localhost -U "$DB_APP_USER" -d "$DB_NAME" -f database/schema/04_readonly_role.sql -q || true
# # The two ALTER ROLE ... SET statements inside 04_readonly_role.sql require
# # superuser and are expected to no-op/fail under datapilot_app; run them here.
# su - postgres -c "psql -d ${DB_NAME} -c \"ALTER ROLE ${DB_RO_USER} SET statement_timeout = '10s';\""
# su - postgres -c "psql -d ${DB_NAME} -c \"ALTER ROLE ${DB_RO_USER} SET idle_in_transaction_session_timeout = '5s';\""

# echo "==> [7/7] Verifying"
# PGPASSWORD="$DB_RO_PASSWORD" psql -h localhost -U "$DB_RO_USER" -d "$DB_NAME" -tAc "SELECT COUNT(*) FROM v_order_line_items;" \
#   | xargs -I{} echo "    v_order_line_items row count (readonly role): {}"

# echo "Done. Set DB_APP_PASSWORD/DB_READONLY_PASSWORD in .env to match if you changed the defaults."

#!/usr/bin/env bash
# ============================================================
# DataPilot :: One-shot database setup (macOS Optimized)
# ============================================================
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

DB_NAME="${DB_NAME:-datapilot}"
DB_APP_USER="${DB_APP_USER:-datapilot_app}"
DB_APP_PASSWORD="${DB_APP_PASSWORD:-datapilot_app_pw}"
DB_RO_USER="${DB_READONLY_USER:-datapilot_readonly}"
DB_RO_PASSWORD="${DB_READONLY_PASSWORD:-datapilot_ro_pw}"

NORTHWIND_SQL_URL="https://raw.githubusercontent.com/pthom/northwind_psql/master/northwind.sql"
RAW_SQL_PATH="data/raw/northwind.sql"

echo "==> [1/7] Ensuring PostgreSQL is installed and running"
if ! command -v psql >/dev/null 2>&1; then
  echo "Error: psql command not found. Run 'brew install postgresql@16' first."
  exit 1
fi
sleep 1

echo "==> [2/7] Creating roles (idempotent)"
psql -d postgres -tAc "SELECT 1 FROM pg_roles WHERE rolname='${DB_APP_USER}'" | grep -q 1 || \
  psql -d postgres -c "CREATE USER ${DB_APP_USER} WITH PASSWORD '${DB_APP_PASSWORD}';"
psql -d postgres -tAc "SELECT 1 FROM pg_roles WHERE rolname='${DB_RO_USER}'" | grep -q 1 || \
  psql -d postgres -c "CREATE USER ${DB_RO_USER} WITH PASSWORD '${DB_RO_PASSWORD}';"

echo "==> [3/7] Creating database (${DB_NAME})"
if [[ "${RESET_DB:-0}" == "1" ]]; then
  psql -d postgres -c "DROP DATABASE IF EXISTS ${DB_NAME};"
fi
psql -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='${DB_NAME}'" | grep -q 1 || {
  psql -d postgres -c "CREATE DATABASE ${DB_NAME};"
  psql -d postgres -c "GRANT ALL PRIVILEGES ON DATABASE ${DB_NAME} TO ${DB_APP_USER};"
  psql -d postgres -c "ALTER DATABASE ${DB_NAME} OWNER TO ${DB_APP_USER};"
}

echo "==> [4/7] Fetching Northwind dataset (if not already present)"
mkdir -p data/raw
if [[ ! -s "$RAW_SQL_PATH" ]]; then
  curl -sf "$NORTHWIND_SQL_URL" -o "$RAW_SQL_PATH"
fi

echo "==> [5/7] Loading schema + data"
TABLE_COUNT=$(PGPASSWORD="$DB_APP_PASSWORD" psql -h localhost -U "$DB_APP_USER" -d "$DB_NAME" -tAc \
  "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public' AND table_name='orders';")
if [[ "$TABLE_COUNT" == "0" ]]; then
  PGPASSWORD="$DB_APP_PASSWORD" psql -h localhost -U "$DB_APP_USER" -d "$DB_NAME" -f "$RAW_SQL_PATH" -q
else
  echo "    (orders table already present, skipping raw load — use RESET_DB=1 to force reload)"
fi

echo "==> [6/7] Applying indexes, analytical views and read-only grants"
PGPASSWORD="$DB_APP_PASSWORD" psql -h localhost -U "$DB_APP_USER" -d "$DB_NAME" -f database/schema/02_indexes.sql -q
PGPASSWORD="$DB_APP_PASSWORD" psql -h localhost -U "$DB_APP_USER" -d "$DB_NAME" -f database/schema/03_views.sql -q
PGPASSWORD="$DB_APP_PASSWORD" psql -h localhost -U "$DB_APP_USER" -d "$DB_NAME" -f database/schema/04_readonly_role.sql -q || true

psql -d "${DB_NAME}" -c "ALTER ROLE ${DB_RO_USER} SET statement_timeout = '10s';"
psql -d "${DB_NAME}" -c "ALTER ROLE ${DB_RO_USER} SET idle_in_transaction_session_timeout = '5s';"

echo "==> [7/7] Verifying"
PGPASSWORD="$DB_RO_PASSWORD" psql -h localhost -U "$DB_RO_USER" -d "$DB_NAME" -tAc "SELECT COUNT(*) FROM v_order_line_items;" \
  | xargs -I{} echo "    v_order_line_items row count (readonly role): {}"

echo "Done. Set DB_APP_PASSWORD/DB_READONLY_PASSWORD in .env to match if you changed the defaults."
