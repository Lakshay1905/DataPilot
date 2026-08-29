# ============================================================
# DataPilot :: Database image
# Extends the official postgres:16 image with the Northwind dataset
# and DataPilot's schema (indexes, analytical views, read-only role)
# pre-baked into /docker-entrypoint-initdb.d/, which Postgres runs
# automatically — in lexical filename order — ONLY on first init of an
# empty data directory. Re-running `docker compose up` against an
# existing volume does NOT re-run these scripts (this is standard
# postgres-image behavior, not a DataPilot-specific limitation).
#
# The bootstrap user created via POSTGRES_USER (set in docker-compose.yml
# to datapilot_app) is a superuser inside this container, which is what
# lets 05-readonly-grants.sql's ALTER ROLE ... SET statements succeed
# without the extra "run as postgres separately" step scripts/setup_db.sh
# needs on a native (non-Docker) install.
# ============================================================
FROM postgres:16

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Fetched at IMAGE BUILD time (not container start), so `docker compose up`
# on subsequent runs doesn't need network access to GitHub.
RUN curl -sf https://raw.githubusercontent.com/pthom/northwind_psql/master/northwind.sql \
    -o /docker-entrypoint-initdb.d/01-northwind.sql

COPY docker/02-create-readonly-role.sh /docker-entrypoint-initdb.d/02-create-readonly-role.sh
COPY database/schema/02_indexes.sql     /docker-entrypoint-initdb.d/03-indexes.sql
COPY database/schema/03_views.sql       /docker-entrypoint-initdb.d/04-views.sql
COPY database/schema/04_readonly_role.sql /docker-entrypoint-initdb.d/05-readonly-grants.sql

RUN chmod +x /docker-entrypoint-initdb.d/02-create-readonly-role.sh
