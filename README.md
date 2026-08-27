# DataPilot

**AI-Powered Natural Language Data Analysis Platform**

DataPilot turns a natural-language business question into a validated SQL
query, executes it against a real analytical database, runs statistical
analysis on the result, picks an appropriate visualization, and explains
the finding in plain English — grounded entirely in real query output,
never invented numbers.

```
Question → Schema Retrieval → SQL Generation → SQL Validation →
Query Execution → Result Validation → Statistical Analysis →
Visualization → Insight Generation → Answer
```

> **Status: Phase 1 of 5 complete.** This phase builds the data foundation
> (database, schema, metadata layer, data-quality pipeline). Phases 2–5
> (AI query engine, analytics/insight engine, Streamlit app, and
> finalization/deployment) are not yet implemented — see [Roadmap](#roadmap).

---

## Dataset

DataPilot Phase 1 uses **Northwind**, a classic relational business/trading
dataset: customers, orders, order line items, products, categories,
employees, suppliers, shippers, and sales regions/territories. It's a real
schema with real foreign-key-enforced relational integrity — a legitimate
stand-in for "a company's transactional database" without fabricating any
data.

- **Source:** [github.com/pthom/northwind_psql](https://github.com/pthom/northwind_psql)
  (public-domain PostgreSQL port of Microsoft's Northwind sample database)
- **Size:** 830 orders · 2,155 order line items · 91 customers · 77 products
  · 8 categories · 9 employees · 29 suppliers · 6 shippers
- **Date range:** 1996-07-04 to 1998-05-06 (fixed historical range — the
  AI layer in Phase 2 will anchor relative terms like "last quarter"
  to this range's max date, not to today's date)
- **Not committed to git.** The raw SQL dump is fetched at setup time by
  `scripts/setup_db.sh` (see [Setup](#setup)) so the repo stays small and
  the data is always sourced fresh from the origin.

## Database

PostgreSQL 16. Beyond the stock Northwind schema, Phase 1 adds:

- **Indexes** on every FK/filter column that didn't already have one
  (`database/schema/02_indexes.sql`)
- **Three analytical views** (`database/schema/03_views.sql`) that
  pre-join and pre-compute the recurring business metric so generated SQL
  in later phases stays simple and correct:
  - `v_order_line_items` — one row per order line, revenue pre-computed
    as `unit_price * quantity * (1 - discount)`, with customer/product/
    category/employee/shipper/date-part columns already joined in
  - `v_order_summary` — one row per order, with total revenue and item count
  - `v_monthly_revenue` — one row per calendar month, pre-aggregated
- **Two DB roles**, enforced at the Postgres privilege level, not just in
  application code:
  - `datapilot_app` — owner role, used only by setup/pipeline scripts
  - `datapilot_readonly` — `SELECT`-only, used for every AI-generated
    query in later phases. Verified by test to actually reject
    `INSERT`/`UPDATE`/`DELETE`/`DROP`, with a 10s statement timeout.

## Metadata layer

Raw `information_schema` introspection tells an LLM *what exists* but not
*what it means*. `ai/schema/business_metadata.py` is a small, hand-curated
layer of plain-English table descriptions, which columns are metrics vs.
dimensions, and a question-category → relevant-tables map. This is merged
with live DB introspection by `ai/schema/metadata_extractor.py` into
`data/processed/schema_metadata.json` — the artifact Phase 2's schema
retrieval step will filter down before ever calling an LLM, instead of
dumping the whole database schema into every prompt.

## Data quality

`pipelines/data_quality_checks.py` runs a fixed battery of checks (nulls
on business-critical columns, orphaned foreign keys, duplicate order
lines, invalid/out-of-order dates, suspicious numeric values) and writes
`data/processed/data_quality_report.json`. Current results on the loaded
data:

| Check | Result |
|---|---|
| Orphaned foreign keys | 0 |
| Duplicate order lines | 0 |
| Suspicious values (negative price/qty, discount outside 0–1) | 0 |
| `orders.ship_region` null | 507 / 830 (61%) |
| `customers.region` null | 60 / 91 (66%) |
| `orders.shipped_date` null | 21 / 830 (unshipped orders) |
| **Composite quality score** | **85 / 100** |

The two high-null findings are genuine: Northwind only populates `region`
for customers/orders in the US. This is exactly the kind of caveat Phase
3's insight generator will surface automatically (e.g. *"region-level
comparisons exclude ~61% of orders with no ship_region on file"*) rather
than silently producing misleading regional breakdowns.

## Project structure

```
DataPilot/
├── app/                    # Streamlit UI (Phase 4)
├── ai/
│   ├── schema/              # ✅ business metadata + extractor (Phase 1)
│   ├── planner/ sql/ validation/ insights/   # Phase 2–3
├── analytics/               # statistics/trends/visualization (Phase 3)
├── database/
│   ├── connection/           # ✅ engine.py — app + read-only engines
│   ├── queries/               # ✅ executor.py — safe, capped query execution
│   └── schema/                 # ✅ indexes, views, readonly-role SQL
├── data/
│   ├── raw/                    # fetched at setup time, gitignored
│   └── processed/               # generated metadata + data-quality JSON, gitignored
├── pipelines/                # ✅ data_quality_checks.py, run_phase1_pipeline.py
├── tests/                    # ✅ 27 tests, all passing
├── config/                   # ✅ settings.py, logging_config.py
├── scripts/                  # ✅ setup_db.sh — reproducible one-shot setup
├── .env.example
├── requirements.txt
└── README.md
```

## Setup

Requirements: Linux/macOS with `sudo`/root, Python 3.10+, internet access
to GitHub (to fetch the dataset) and the Ubuntu package mirrors (to
install PostgreSQL if it isn't already installed).

```bash
# 1. Clone and enter the project
git clone <your-fork-url> DataPilot && cd DataPilot

# 2. Python dependencies
pip install -r requirements.txt

# 3. Environment file
cp .env.example .env
# Defaults in .env.example already match what setup_db.sh creates,
# so no edits are required to run locally. Edit later to set a real
# LLM API key when Phase 2 lands, and to change DB passwords for
# any non-local deployment.

# 4. Provision the database (installs PostgreSQL if missing, creates
#    roles + database, downloads Northwind, loads it, applies indexes/
#    views/grants). Safe to re-run.
chmod +x scripts/setup_db.sh
sudo ./scripts/setup_db.sh
#   To wipe and reload from scratch: RESET_DB=1 sudo ./scripts/setup_db.sh

# 5. Run the Phase 1 pipeline (connectivity check → metadata extraction
#    → data quality report)
python -m pipelines.run_phase1_pipeline

# 6. Run tests
pytest -v
```

Expected result: `27 passed`, and two new files under `data/processed/`:
`schema_metadata.json` and `data_quality_report.json`.

## Roadmap

- **Phase 1 — Data Foundation** ✅ *(this README)*
- **Phase 2 — AI Query Engine:** NL understanding, schema retrieval, SQL
  generation/validation, execution with retry-on-error, conversational context
- **Phase 3 — Analytics & Insight Engine:** trend/growth/correlation
  analysis, multi-step questions, automatic chart selection, insight generation
- **Phase 4 — Application:** Streamlit UI (Ask Data / Explore Data / Query
  History / Data Quality / AI Details)
- **Phase 5 — Finalization:** full test suite, Docker, deployment docs,
  architecture diagrams
