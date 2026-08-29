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

> **Status: Phase 5 of 5 complete.** All five phases are implemented,
> tested, and documented: data foundation, AI query engine, analytics &
> insight engine, the Streamlit application, and finalization (error
> handling, performance, security review, Docker, deployment docs).
> DataPilot is feature-complete for its intended scope.

---

## Architecture

```mermaid
flowchart TD
    U["User<br/>(Streamlit browser)"] --> APP["Streamlit App<br/>(app/)"]

    subgraph AI["AI layer (ai/)"]
        LLM["llm_client.py<br/>Anthropic / Gemini / OpenAI"]
        QU["query_understanding.py"]
        SR["metadata_retrieval.py<br/>(deterministic, no LLM)"]
        SG["sql_generator.py"]
        VAL["sql_validator.py<br/>(deterministic, no LLM)"]
        INS["insight_generator.py"]
    end

    subgraph ANALYTICS["Analytics layer (analytics/)"]
        QE["query_engine.py<br/>orchestrator"]
        STAT["statistics/ + trends/"]
        CHART["visualization/<br/>chart_selector + chart_builder"]
        AE["analysis_engine.py<br/>top-level orchestrator"]
    end

    subgraph DB["Database layer"]
        RO[("datapilot_readonly role<br/>SELECT-only, enforced by Postgres")]
        OWNER[("datapilot_app role<br/>owner — setup/pipelines only")]
        PG[("PostgreSQL 16<br/>Northwind + views")]
    end

    APP --> AE
    AE --> QU --> LLM
    AE --> SR
    QE --> SG --> LLM
    QE --> VAL
    VAL -->|validated SQL| RO --> PG
    AE --> STAT
    AE --> CHART
    AE --> INS --> LLM
    OWNER -->|setup, metadata extraction,<br/>data quality checks| PG
```

**Two safety layers, independent of each other:** the `datapilot_readonly`
role physically cannot execute writes (enforced by PostgreSQL grants —
verified by test, see `tests/test_db_connection.py`), and `sql_validator.py`
rejects unsafe SQL *before* it ever reaches the database, with zero
dependency on the LLM behaving. Either one failing doesn't compromise the
other.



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

### Schema (core tables + the analytical views layered on top)

```mermaid
erDiagram
    CUSTOMERS ||--o{ ORDERS : places
    EMPLOYEES ||--o{ ORDERS : handles
    SHIPPERS  ||--o{ ORDERS : ships
    ORDERS    ||--|{ ORDER_DETAILS : contains
    PRODUCTS  ||--o{ ORDER_DETAILS : "sold as"
    CATEGORIES ||--o{ PRODUCTS : classifies
    SUPPLIERS ||--o{ PRODUCTS : supplies
    EMPLOYEES ||--o{ EMPLOYEE_TERRITORIES : covers
    TERRITORIES ||--o{ EMPLOYEE_TERRITORIES : "covered by"
    REGION    ||--o{ TERRITORIES : contains

    CUSTOMERS {
        string customer_id PK
        string company_name
        string country
        string region
    }
    ORDERS {
        int order_id PK
        string customer_id FK
        int employee_id FK
        int ship_via FK
        date order_date
        date shipped_date
    }
    ORDER_DETAILS {
        int order_id FK
        int product_id FK
        numeric unit_price
        int quantity
        numeric discount
    }
    PRODUCTS {
        int product_id PK
        string product_name
        int category_id FK
        int supplier_id FK
        numeric unit_price
    }
```

`v_order_line_items` / `v_order_summary` / `v_monthly_revenue` (Phase 1's
analytical views, `database/schema/03_views.sql`) sit on top of this
schema and are what SQL generation targets for almost all questions —
see [Metadata layer](#metadata-layer) below for why.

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

## AI Query Engine (Phase 2)

Turns a natural-language question into validated, executed SQL and a
result — the pipeline from spec section 8:

```
Question
  → Query Understanding      (ai/planner/query_understanding.py — LLM)
  → Schema Retrieval          (ai/schema/metadata_retrieval.py — deterministic keyword scoring)
  → SQL Generation              (ai/sql/sql_generator.py — LLM)
  → SQL Validation                (ai/validation/sql_validator.py — deterministic)
  → Execution                       (database/queries/executor.py — read-only role)
  → [on failure: SQL Correction → retry, bounded by SQL_MAX_RETRIES]
  → Result Validation                 (ai/validation/result_validator.py — deterministic)
```

All orchestrated by `ai/query_engine.py::answer_question()`.

### Design choices worth calling out

- **LLM calls are isolated behind an abstract `LLMClient`** (`ai/llm_client.py`).
  Every AI module depends on that interface, never on the `anthropic` SDK
  directly — swapping providers means adding one subclass, not touching
  the pipeline. `get_llm_client()` reads `LLM_PROVIDER` from `.env` and
  returns a `NullLLMClient` (fails loudly and clearly on first use) if
  nothing is configured, so the rest of the app can still start up.
- **Schema retrieval is deliberately NOT an LLM call.** It's cheap
  deterministic keyword scoring against the business metadata layer —
  fast, free, and it keeps the SQL-generation prompt small and focused
  instead of dumping the whole database schema every time.
- **SQL validation has zero LLM dependency.** It's pure, fully
  unit-testable logic (single-statement enforcement via `sqlparse`,
  forbidden-keyword scanning, unknown-table rejection with CTE-alias
  awareness, automatic `LIMIT` injection) that can't be talked out of
  rejecting something by clever prompting. It's a second, independent
  safety layer on top of the read-only DB role from Phase 1.
- **Retry is bounded and error-driven**, not a blind re-ask: a failed
  attempt (validation OR execution) feeds its specific error message
  back into a correction prompt (`ai/sql/sql_generator.py::correct_sql`).
  Capped by `SQL_MAX_RETRIES` (default 2 → 3 total attempts).
- **Conversation context is structured, not raw chat history**
  (`ai/planner/conversation_context.py`) — a bounded FIFO of
  `(question, sql, tables_used, result_summary)` tuples, rendered as a
  compact text block for follow-up prompts.

### Testing strategy (important — read this if the numbers below surprise you)

Real LLM inference quality can't be unit-tested deterministically without
burning API calls against non-deterministic output. So the 95 tests in
`tests/` split responsibility deliberately:

- **Deterministic components** (validation, schema retrieval, result
  checks, conversation context) are tested directly against real inputs/outputs.
- **LLM-dependent components** (query understanding, SQL generation,
  correction, and the full orchestrator) are tested with a scripted
  `tests/fakes.py::FakeLLMClient` that returns exact, controlled responses
  — this proves prompt construction, JSON parsing, the retry loop, and
  every safety layer work correctly together, running against the REAL
  Postgres database. What it can't prove is real model output quality.
- **`scripts/smoke_test_llm.py`** is the complement: it makes real calls
  to your configured provider so you can confirm actual NL→SQL quality.
  Not part of the automated suite (costs real API credits). The
  `AnthropicLLMClient` itself was verified to reach the real Anthropic API
  end-to-end (confirmed via a live 401-on-invalid-key round trip) — you
  just need a valid key to see real answers.

Run it after adding your key to `.env`:

```bash
python scripts/smoke_test_llm.py
# or a specific question:
python scripts/smoke_test_llm.py "Which employees have the highest sales?"
```

### Multiple LLM providers

`ai/llm_client.py` supports Anthropic, Gemini, and OpenAI out of the box.
Switch providers by changing two lines in `.env` — no code changes:

```bash
LLM_PROVIDER=gemini        # or "anthropic" / "openai"
GEMINI_API_KEY=your-key-here
```

## Analytics & Insight Engine (Phase 3)

This is what makes DataPilot "an AI data analyst" rather than "a chatbot
that generates SQL" (spec section 1). `analytics/analysis_engine.py::analyze_question()`
wraps Phase 2's single-query pipeline with everything that turns a raw
result into an actual analysis:

```
Question
  → (multi-step decomposition, if needed: ai/planner/multi_step.py)
  → query engine (Phase 2: understanding → SQL → validation → execution)
  → statistical/trend processing  (analytics/statistics, analytics/trends)
  → chart selection                 (analytics/visualization/chart_selector.py)
  → data-quality-aware caveats        (ai/insights/data_quality_notes.py)
  → insight generation, grounded in the above (ai/insights/insight_generator.py)
```

### Modules

- **`analytics/statistics/descriptive.py`** — pure pandas/numpy: descriptive
  stats (mean/median/std/percentiles), ranking with % contribution
  (`rank_and_contribute` — the exact computation behind "Product A
  contributed 18.4% of total revenue"), and correlation.
- **`analytics/trends/trend_analysis.py`** — period-over-period change,
  trend direction via linear regression slope (not just first-vs-last,
  which is noisy), moving averages, year-over-year comparison.
- **`analytics/visualization/chart_selector.py`** — picks a chart type from
  the SHAPE of the result (time series → line, category comparison → bar,
  ranking → horizontal bar, single numeric column + many rows →
  histogram, two numeric columns → scatter, single value → KPI card),
  never decoratively.
- **`analytics/visualization/chart_builder.py`** — turns a `ChartSpec` into
  an actual Plotly `go.Figure`, ready for `st.plotly_chart()` in Phase 4.
- **`ai/insights/insight_generator.py`** — LLM-based, but numbers are
  computed FIRST by the modules above and handed to the LLM as a FACTS
  list it may narrate but not alter or invent. This is enforced by
  construction (the fact list is built in pure Python, independently
  testable) rather than by hoping the model behaves.
- **`ai/insights/data_quality_notes.py`** — cross-references the Phase 1
  data-quality report against the columns actually used in a query, and
  detects when the most recent period in a trend is a partial period
  (the dataset ends mid-month) — both surfaced as caveats attached to
  the answer, e.g. *"ship_region is missing for 61% of rows — results
  grouped by this field may under-represent affected rows."*
- **`ai/planner/multi_step.py`** — for questions needing more than one
  query (*"Which regions declined, and which categories drove it?"*),
  decomposes into self-contained sub-questions, each run through the
  normal single-query pipeline and combined for a synthesized answer.

### Testing strategy

Same split as Phase 2: deterministic components (statistics, trends,
chart selection, data-quality caveats) are tested directly against real
computed output; LLM-dependent components (insight generation, multi-step
planning, and the full `analyze_question()` orchestrator) are tested with
the scripted `FakeLLMClient` against the REAL Postgres database — 65 new
tests specifically verify that every number an insight bullet is allowed
to mention actually came from a `RankingResult`/`TrendResult`/etc., not
from the question text or the model's imagination.

## Application (Phase 4)

A Streamlit app connecting every prior phase into a usable product. Run
with `streamlit run app/Home.py`. Pages (Streamlit auto-generates the
sidebar nav from `app/pages/`):

- **Overview** (`app/Home.py`) — DB connectivity status, dataset stats,
  clickable quick-start questions, recent analyses, full table/view list.
- **💬 Ask Data** — the main conversational interface. Chat-style: each
  answer shows the top insight inline, with chart + full insights +
  data-quality warnings + a collapsed "How this was answered" panel
  below. Follow-up questions work naturally — conversation context
  persists across turns via `ConversationContext` in `st.session_state`.
- **🔍 Explore Data** — browse any table/view's schema, foreign keys, a
  live row preview, and quick descriptive stats on any numeric column.
- **🕘 Query History** — every analysis run this session, inspectable and
  re-runnable.
- **✅ Data Quality** — the Phase 1 report, live and recomputable from the UI.
- **🛠️ AI / Query Details** — full transparency deep-dive for any past
  analysis: extracted intent (JSON), tables considered, every SQL
  generation attempt (including failed/corrected ones), and the exact
  FACTS list handed to the insight-generation LLM.

### Design choices worth calling out

- **No mock functionality.** Every page calls the real Phase 1–3
  pipeline against the real database — Explore Data's previews, Data
  Quality's report, and Ask Data's answers are all live.
- **Shared rendering, not duplicated per page.**
  `app/components/result_display.py` renders an `AnalysisResponse`
  identically whether it's a live answer (Ask Data) or a replayed one
  (Query History, AI Query Details) — one code path, so the two views
  can't silently drift apart.
- **LLM client lives in `st.session_state`**, created once via
  `ai.llm_client.get_llm_client()` and reused across reruns/pages —
  Streamlit reruns the whole script on every interaction, so anything
  that shouldn't be recreated each time has to be session-scoped.

### Testing strategy

Same LLM-isolation pattern as Phases 2–3, extended to the UI layer using
`streamlit.testing.v1.AppTest`: each page's script is actually *run* (not
just imported), with a `FakeLLMClient` pre-seeded into `session_state`
for pages that need one. This caught a real bug during development (the
AI/Query Details page reading `resp.intent` instead of
`resp.query_response.intent`) that an import-only smoke test would have
missed. 19 new tests cover all 6 pages, including the empty-state,
seeded-history, multi-step, and query-failure paths. The app was also
manually verified to actually start and serve HTTP 200 via
`streamlit run`.

## Project structure

```
DataPilot/
├── app/
│   ├── Home.py                # ✅ entrypoint / Overview page (Phase 4)
│   ├── pages/                   # ✅ Ask Data, Explore Data, Query History, Data Quality, AI/Query Details
│   ├── components/                # ✅ state.py (session state), result_display.py (shared rendering)
│   └── ui/                          # ✅ theme.py (page config)
├── ai/
│   ├── llm_client.py         # ✅ provider-agnostic LLM abstraction (Anthropic/Gemini/OpenAI)
│   ├── query_engine.py         # ✅ single-query pipeline orchestrator (Phase 2)
│   ├── schema/                   # ✅ business metadata, extractor, retrieval (Phase 1-2)
│   ├── planner/                    # ✅ query understanding, conversation context, multi-step (Phase 2-3)
│   ├── sql/                          # ✅ SQL generation + correction (Phase 2)
│   ├── validation/                     # ✅ SQL + result validation (Phase 2)
│   ├── insights/                         # ✅ insight generation + data-quality caveats (Phase 3)
├── analytics/
│   ├── analysis_engine.py    # ✅ Phase 3 top-level orchestrator
│   ├── statistics/             # ✅ descriptive stats, ranking, correlation
│   ├── trends/                   # ✅ period-over-period, YoY, moving average
│   └── visualization/              # ✅ chart type selection + Plotly figure building
├── database/
│   ├── connection/           # ✅ engine.py — app + read-only engines
│   ├── queries/                # ✅ executor.py — safe, capped query execution
│   └── schema/                   # ✅ indexes, views, readonly-role SQL
├── data/
│   ├── raw/                    # fetched at setup time, gitignored
│   └── processed/                 # generated metadata + data-quality JSON, gitignored
├── pipelines/                # ✅ data_quality_checks.py, run_phase1_pipeline.py
├── tests/                    # ✅ 194 tests, all passing
├── config/                   # ✅ settings.py, logging_config.py
├── scripts/                  # ✅ setup_db.sh, smoke_test_llm.py
├── docker/                   # ✅ postgres.Dockerfile, readonly-role init script (Phase 5)
├── Dockerfile                # ✅ app image (Phase 5)
├── docker-compose.yml        # ✅ db + app orchestration (Phase 5)
├── .dockerignore
├── .env.example
├── requirements.txt
└── README.md
```


## Sample analytical questions

Things to try on the Ask Data page (all verified against the real
dataset while building Phase 3):

- "What were the top 5 products by revenue?"
- "Which category had the highest revenue?"
- "What is the average order value?"
- "Show me the monthly revenue trend"
- "Which employees have the highest sales?"
- "What is revenue by customer country?" *(triggers a data-quality
  caveat — country is populated, but `region` is mostly null for
  non-US customers)*
- "Which regions had declining revenue, and which categories drove it?"
  *(multi-step: decomposes into sub-questions automatically)*
- Follow-ups work conversationally: ask the above, then "Compare that
  with the previous quarter" or "Break that down by category."

## Security

- **No secrets in code or git.** All credentials come from environment
  variables (`.env`, gitignored; `.env.example` ships with blanks).
  `.dockerignore` explicitly excludes `.env` from the image — the
  containerized app reads config from real container env vars set in
  `docker-compose.yml`, never from a baked-in file.
- **Read-only enforcement is physical, not just conventional.** The
  `datapilot_readonly` Postgres role cannot execute
  `INSERT`/`UPDATE`/`DELETE`/`DROP`/etc. regardless of what SQL reaches
  it — verified by test (`tests/test_db_connection.py`), not just
  assumed.
- **A second, independent layer** (`ai/validation/sql_validator.py`)
  rejects unsafe SQL before execution: single-statement enforcement,
  forbidden-keyword scanning, unknown-table rejection. Zero LLM
  dependency, so it can't be prompted around.
- **Query limits enforced twice:** a Postgres-level `statement_timeout`
  (10s default) set on every connection, and an app-level row cap with
  automatic `LIMIT` injection plus truncation flagged in the response.
- **Errors are sanitized before reaching the user.** Streamlit's default
  behavior of showing a full traceback on an uncaught exception is
  overridden by `app/components/errors.py::friendly_errors` on every
  DB-dependent page — the real exception is logged for the operator, the
  user sees a short, non-technical message.
- **The Explore Data page's only free-form-looking SQL interpolation**
  (`SELECT * FROM {table_name}`) uses a `table_name` sourced exclusively
  from a `st.selectbox` populated from the known schema object list —
  never from free text — so it isn't user-controlled input.

## Known limitations

- **The dataset is historical** (1996–1998, fixed). SQL generation is
  instructed to anchor relative time phrases ("last quarter") to the
  data's own max date, not the real calendar date — but this is a
  deliberate demo-dataset constraint, not something a production
  deployment against live data would need.
- **Query History and Ask Data's conversation are session-scoped**
  (`st.session_state`), not persisted to a database — they reset on
  browser refresh / server restart. A real multi-user deployment would
  want these in a table.
- **No authentication/authorization layer.** DataPilot assumes a single
  trusted user per session; adding login would be a natural next step
  before any multi-tenant deployment.
- **LLM output quality depends on your chosen provider/model.** The
  automated test suite verifies the *pipeline* (validation, retry,
  execution, safety) deterministically via a scripted fake client —
  actual natural-language-to-SQL quality should be spot-checked with
  `scripts/smoke_test_llm.py` against your real provider.

## Docker

```bash
cp .env.example .env
# edit .env: set LLM_PROVIDER and the matching *_API_KEY

docker compose up --build
# first build fetches Northwind + builds both images; subsequent
# `docker compose up` reuses the persisted volumes (no rebuild needed
# unless you change code/dependencies)
```

Then open **http://localhost:8501**.

- The `db` service exposes Postgres on **host port 5433** (not 5432) —
  chosen specifically to avoid colliding with a Postgres you might
  already be running natively or via another project's container. Only
  matters if you connect to the DB directly from your host (e.g.
  `psql -h localhost -p 5433 ...`); the `app` container always reaches
  it internally at `db:5432` regardless.
- Data persists in two named Docker volumes (`datapilot_pgdata`,
  `datapilot_processed_data`) across `docker compose down` / `up`. Use
  `docker compose down -v` to wipe everything and start fresh.
- To rebuild from scratch: `docker compose down -v && docker compose up --build`.

> **Note:** the Docker setup was built and reviewed carefully (Dockerfile
> and docker-compose.yml syntax validated, and it reuses the exact same
> SQL scripts already verified working in the native `scripts/setup_db.sh`
> path), but this sandbox has no Docker daemon available to run an actual
> end-to-end build. Please verify `docker compose up --build` on your
> machine and let me know if anything needs adjusting.

## Setup

Two ways to run DataPilot: **native** (Python + a locally installed
Postgres) or **Docker** (see [Docker](#docker) above — simplest if you
already have Docker installed). Native instructions below.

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
# LLM API key (ANTHROPIC_API_KEY, GEMINI_API_KEY, or OPENAI_API_KEY —
# matching whichever LLM_PROVIDER you set), and to change DB passwords
# for any non-local deployment.

# 4. Provision the database (installs PostgreSQL if missing, creates
#    roles + database, downloads Northwind, loads it, applies indexes/
#    views/grants). Safe to re-run.
chmod +x scripts/setup_db.sh
sudo ./scripts/setup_db.sh
#   To wipe and reload from scratch: RESET_DB=1 sudo ./scripts/setup_db.sh
#   If port 5432 is already in use by another local Postgres/Docker
#   instance (a real conflict hit while building this project — see
#   Known limitations), run Postgres on a different port instead and
#   set DB_PORT in .env to match before running this script.

# 5. Run the Phase 1 pipeline (connectivity check → metadata extraction
#    → data quality report)
python -m pipelines.run_phase1_pipeline

# 6. Run tests
pytest -v

# 7. (Optional, requires a real LLM API key) Try the full analysis engine live:
#    set LLM_PROVIDER + the matching *_API_KEY in .env, then:
python scripts/smoke_test_llm.py

# 8. Launch the app
streamlit run app/Home.py
```

Expected result: `194 passed`, and two new files under `data/processed/`:
`schema_metadata.json` and `data_quality_report.json`. Step 8 opens the
app at http://localhost:8501 — start on Ask Data and try one of the
quick-start questions from the Overview page.

## Roadmap

- **Phase 1 — Data Foundation** ✅
- **Phase 2 — AI Query Engine** ✅
- **Phase 3 — Analytics & Insight Engine** ✅
- **Phase 4 — Application** ✅
- **Phase 5 — Finalization** ✅ *(this README)* — error handling
  (`app/components/errors.py`), performance (`st.cache_data` on schema
  metadata), security review, Docker + docker-compose, architecture/
  database diagrams, sample questions, known limitations, 194 passing tests
