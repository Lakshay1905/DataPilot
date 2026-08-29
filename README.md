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

**🔗 Live demo:** [datapilot-project.streamlit.app](https://datapilot-project.streamlit.app/)

---

## What it is

DataPilot is **not** "a chatbot that generates SQL." It's an AI data
analyst: it understands a question, retrieves only the relevant schema,
generates and validates SQL, executes it read-only, runs real statistical
analysis on the result, picks a chart that actually fits the data's
shape, and writes insights that are only allowed to reference numbers a
Python computation already produced — the LLM cannot invent a metric,
because the numbers it's allowed to talk about are handed to it as a
fixed list, not left to its imagination.

It's built for business analysts, data analysts, PMs, and data teams who
want answers from a database without writing SQL every time, while
keeping every answer inspectable: the generated SQL, the tables
considered, every retry attempt, and the exact facts behind an insight
are all one click away.

## Key features

- **Natural-language Q&A** grounded in a real Postgres database — not a
  toy in-memory dataset.
- **Two independent safety layers**: a Postgres role that is physically
  incapable of writing (`INSERT`/`UPDATE`/`DELETE`/`DROP` all rejected at
  the database level, not just in application code), plus a deterministic
  SQL validator with zero LLM dependency that rejects unsafe SQL before
  it's ever executed.
- **Error-driven, bounded retry** — a failed SQL attempt (validation or
  execution) feeds its specific error back into a correction prompt,
  capped at a configurable retry limit.
- **Real statistics, not vibes**: descriptive stats, ranking with exact
  percentage contribution, trend direction via linear regression,
  period-over-period and year-over-year change, correlation — all pure
  pandas/numpy, independently testable.
- **Automatic chart selection** based on the shape of the result (time
  series → line, ranking → horizontal bar, distribution → histogram,
  relationship → scatter, single value → KPI card) — never decorative.
- **Grounded insight generation**: every number an insight bullet can
  mention was computed first by deterministic code and handed to the LLM
  as a fixed FACTS list it may narrate but not alter.
- **Data-quality-aware answers** — the app cross-references a live data
  quality report and automatically attaches caveats like _"ship_region is
  missing for 61% of rows — this breakdown may under-represent affected
  orders"_ instead of silently producing a misleading chart.
- **Multi-step question decomposition** for questions that need more than
  one query (_"which regions declined, and which categories drove it?"_).
- **Conversational follow-ups** with structured (not raw-history) context.
- **Full transparency** — every answer can be traced back through its
  extracted intent, the SQL it ran, every generation/retry attempt, and
  the exact facts given to the insight generator.
- **Provider-agnostic LLM layer** — Anthropic, Gemini, or OpenAI, switched
  via one `.env` variable, no code changes.
- **211 automated tests**, a working Streamlit app, and a Docker deployment.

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
rejects unsafe SQL _before_ it ever reaches the database, with zero
dependency on the LLM behaving. Either one failing doesn't compromise the
other.

### The pipeline, end to end

```
Question
  → Query Understanding   (ai/planner/query_understanding.py — LLM)
  → Schema Retrieval        (ai/schema/metadata_retrieval.py — deterministic keyword scoring)
  → SQL Generation             (ai/sql/sql_generator.py — LLM)
  → SQL Validation                (ai/validation/sql_validator.py — deterministic)
  → Execution                        (database/queries/executor.py — read-only role)
  → [on failure: SQL Correction → retry, bounded]
  → Result Validation                  (ai/validation/result_validator.py — deterministic)
  → (multi-step decomposition when needed: ai/planner/multi_step.py)
  → Statistical/Trend Processing         (analytics/statistics, analytics/trends)
  → Chart Selection                        (analytics/visualization/)
  → Data-Quality-Aware Caveats               (ai/insights/data_quality_notes.py)
  → Insight Generation, grounded in the above  (ai/insights/insight_generator.py)
```

Orchestrated end-to-end by `analytics/analysis_engine.py::analyze_question()`
(which itself wraps `ai/query_engine.py::answer_question()` for the
single-query core).

### Design choices worth knowing about

- **LLM calls are isolated behind an abstract `LLMClient`** (`ai/llm_client.py`).
  Every AI module depends on that interface, never on a provider SDK
  directly — swapping providers means adding one subclass, not touching
  the pipeline. `get_llm_client()` reads `LLM_PROVIDER` from `.env` and
  returns a `NullLLMClient` (fails loudly and clearly on first use) if
  nothing is configured, so the rest of the app can still start up.
  Transient provider failures (rate limits, 5xx, timeouts) are retried
  automatically with short exponential backoff; non-transient failures
  (bad auth, malformed request) fail immediately instead of wasting time.
- **Schema retrieval is deliberately NOT an LLM call.** It's cheap
  deterministic keyword scoring against a hand-curated business metadata
  layer — fast, free, and it keeps the SQL-generation prompt small and
  focused instead of dumping the whole database schema every time.
- **SQL validation has zero LLM dependency.** Pure, fully unit-testable
  logic (single-statement enforcement via `sqlparse`, forbidden-keyword
  scanning, unknown-table rejection with CTE-alias awareness, automatic
  `LIMIT` injection) that can't be talked out of rejecting something by
  clever prompting.
- **Retry is bounded and error-driven**, not a blind re-ask: a failed
  attempt (validation OR execution) feeds its specific error message back
  into a correction prompt. Capped by `SQL_MAX_RETRIES` (default 2 → 3
  total attempts).
- **Conversation context is structured, not raw chat history**
  (`ai/planner/conversation_context.py`) — a bounded FIFO of
  `(question, sql, tables_used, result_summary)` tuples, rendered as a
  compact text block for follow-up prompts.
- **Insight generation can't invent numbers by construction**, not by
  hoping the model behaves: `ai/insights/insight_generator.py` builds a
  FACTS list from real `RankingResult`/`TrendResult`/etc. objects first,
  and the system prompt instructs the model to narrate only those
  numbers — independently testable and inspectable in the app's
  transparency panel.
- **No mock functionality anywhere.** Every page in the app calls the
  real pipeline against the real database.
- **Shared rendering, not duplicated per page.**
  `app/components/result_display.py` renders an analysis result
  identically whether it's a live answer or a replayed one from history —
  one code path, so views can't silently drift apart.

## Dataset & database

Uses **Northwind**, a classic relational business/trading dataset:
customers, orders, order line items, products, categories, employees,
suppliers, shippers, and sales regions/territories — a real schema with
real foreign-key-enforced relational integrity.

- **Source:** [github.com/pthom/northwind_psql](https://github.com/pthom/northwind_psql)
  (public-domain PostgreSQL port of Microsoft's Northwind sample database)
- **Size:** 830 orders · 2,155 order line items · 91 customers · 77 products
  · 8 categories · 9 employees · 29 suppliers · 6 shippers
- **Date range:** 1996-07-04 to 1998-05-06 (fixed historical range — SQL
  generation anchors relative terms like "last quarter" to this range's
  max date, not to today's real calendar date)
- **Not committed to git.** The raw SQL dump is fetched at setup time
  (see [Setup](#setup)) so the repo stays small.

PostgreSQL 16. Beyond the stock Northwind schema, DataPilot adds:

- **Indexes** on every FK/filter column that didn't already have one
  (`database/schema/02_indexes.sql`)
- **Three analytical views** (`database/schema/03_views.sql`) that
  pre-join and pre-compute the recurring business metric, so generated
  SQL stays simple and correct instead of hallucinating multi-table joins:
  - `v_order_line_items` — one row per order line, revenue pre-computed
    as `unit_price * quantity * (1 - discount)`, with customer/product/
    category/employee/shipper/date-part columns already joined in
  - `v_order_summary` — one row per order, with total revenue and item count
  - `v_monthly_revenue` — one row per calendar month, pre-aggregated
- **Two DB roles**, enforced at the Postgres privilege level, not just in
  application code:
  - `datapilot_app` — owner role, used only by setup/pipeline scripts
  - `datapilot_readonly` — `SELECT`-only, used for every AI-generated
    query. Verified by test to actually reject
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

`v_order_line_items` / `v_order_summary` / `v_monthly_revenue` sit on top
of this schema and are what SQL generation targets for almost all
questions — see [Metadata layer](#metadata-layer) below for why.

## Metadata layer

Raw `information_schema` introspection tells an LLM _what exists_ but not
_what it means_. `ai/schema/business_metadata.py` is a small, hand-curated
layer of plain-English table descriptions, which columns are metrics vs.
dimensions, and a question-category → relevant-tables map. This is merged
with live DB introspection by `ai/schema/metadata_extractor.py` into
`data/processed/schema_metadata.json` — the artifact the schema-retrieval
step filters down before ever calling an LLM, instead of dumping the
whole database schema into every prompt.

## Data quality

`pipelines/data_quality_checks.py` runs a fixed battery of checks (nulls
on business-critical columns, orphaned foreign keys, duplicate order
lines, invalid/out-of-order dates, suspicious numeric values) and writes
`data/processed/data_quality_report.json`, live-viewable and
recomputable from the app's Data Quality page. Current results on the
loaded data:

| Check                                                        | Result                      |
| ------------------------------------------------------------ | --------------------------- |
| Orphaned foreign keys                                        | 0                           |
| Duplicate order lines                                        | 0                           |
| Suspicious values (negative price/qty, discount outside 0–1) | 0                           |
| `orders.ship_region` null                                    | 507 / 830 (61%)             |
| `customers.region` null                                      | 60 / 91 (66%)               |
| `orders.shipped_date` null                                   | 21 / 830 (unshipped orders) |
| **Composite quality score**                                  | **85 / 100**                |

The two high-null findings are genuine: Northwind only populates `region`
for customers/orders in the US. The insight generator surfaces this
automatically (e.g. _"region-level comparisons exclude ~61% of orders
with no ship_region on file"_) rather than silently producing a
misleading regional breakdown.

## The application

A Streamlit app connecting every layer into a usable product. Pages
(Streamlit auto-generates the sidebar nav from `app/pages/`):

- **Overview** (`app/Home.py`) — DB connectivity status, dataset stats,
  clickable quick-start questions, recent analyses, full table/view list.
- **💬 Ask Data** — the main conversational interface. Chat-style: each
  answer shows the top insight inline, with chart + full insights +
  data-quality warnings + a collapsed "How this was answered" panel
  below. Follow-up questions work naturally — conversation context
  persists across turns.
- **🔍 Explore Data** — browse any table/view's schema, foreign keys, a
  live row preview, and quick descriptive stats on any numeric column.
- **🕘 Query History** — every analysis run this session, inspectable and
  re-runnable.
- **✅ Data Quality** — the report above, live and recomputable from the UI.
- **🛠️ AI / Query Details** — full transparency deep-dive for any past
  analysis: extracted intent (JSON), tables considered, every SQL
  generation attempt (including failed/corrected ones), and the exact
  FACTS list handed to the insight-generation LLM.

Graceful failure handling throughout: `app/components/errors.py`'s
`friendly_errors` context manager wraps every DB-dependent page — the
real exception is logged for the operator, the user sees a short,
non-technical message instead of a raw traceback. Schema metadata is
cached (`st.cache_data`) so it isn't re-read/re-extracted on every
Streamlit rerun.

## Tech stack

| Layer         | Technology                                                                 |
| ------------- | -------------------------------------------------------------------------- |
| Database      | PostgreSQL 16, SQLAlchemy, psycopg2                                        |
| AI            | Anthropic / Google Gemini / OpenAI (pluggable)                             |
| Analytics     | pandas, NumPy, SciPy, scikit-learn                                         |
| Visualization | Plotly, Streamlit                                                          |
| Validation    | sqlparse (SQL safety), pure Python (result checks)                         |
| Testing       | pytest, `streamlit.testing.v1.AppTest`                                     |
| Deployment    | Docker + Docker Compose, Streamlit Community Cloud, Neon (hosted Postgres) |

## Project structure

```
DataPilot/
├── app/
│   ├── Home.py              # Entrypoint / Overview page
│   ├── pages/                 # Ask Data, Explore Data, Query History, Data Quality, AI/Query Details
│   ├── components/              # state.py (session state), result_display.py, errors.py
│   └── ui/                        # theme.py (page config)
├── ai/
│   ├── llm_client.py         # Provider-agnostic LLM abstraction + retry logic
│   ├── query_engine.py         # Single-query pipeline orchestrator
│   ├── schema/                   # Business metadata, extractor, retrieval
│   ├── planner/                    # Query understanding, conversation context, multi-step
│   ├── sql/                          # SQL generation + correction
│   ├── validation/                     # SQL + result validation
│   └── insights/                         # Insight generation + data-quality caveats
├── analytics/
│   ├── analysis_engine.py    # Top-level orchestrator
│   ├── statistics/             # Descriptive stats, ranking, correlation
│   ├── trends/                   # Period-over-period, YoY, moving average
│   └── visualization/              # Chart type selection + Plotly figure building
├── database/
│   ├── connection/            # engine.py — app + read-only engines
│   ├── queries/                 # executor.py — safe, capped query execution
│   └── schema/                    # Indexes, views, readonly-role SQL
├── data/
│   ├── raw/                     # Fetched at setup time, gitignored
│   └── processed/                  # Generated metadata + data-quality JSON, gitignored
├── pipelines/                 # data_quality_checks.py, run_phase1_pipeline.py
├── tests/                     # 211 tests, all passing
├── config/                    # settings.py, logging_config.py
├── scripts/                   # setup_db.sh, smoke_test_llm.py
├── docker/                    # postgres.Dockerfile, readonly-role init script
├── Dockerfile                  # App image
├── docker-compose.yml          # db + app orchestration
├── .dockerignore
├── .env.example
├── requirements.txt
└── README.md
```

## Sample analytical questions

Things to try on the Ask Data page:

- "What were the top 5 products by revenue?"
- "Which category had the highest revenue?"
- "What is the average order value?"
- "Show me the monthly revenue trend"
- "Which employees have the highest sales?"
- "What is revenue by customer country?" _(triggers a data-quality
  caveat — country is populated, but `region` is mostly null for
  non-US customers)_
- "Which regions had declining revenue, and which categories drove it?"
  _(multi-step: decomposes into sub-questions automatically)_
- Follow-ups work conversationally: ask the above, then "Compare that
  with the previous quarter" or "Break that down by category."

## Security

- **No secrets in code or git.** All credentials come from environment
  variables (`.env`, gitignored; `.env.example` ships with blanks).
  `.dockerignore` explicitly excludes `.env` from the image — the
  containerized app reads config from real container env vars, never
  from a baked-in file.
- **Read-only enforcement is physical, not just conventional.** The
  `datapilot_readonly` Postgres role cannot execute
  `INSERT`/`UPDATE`/`DELETE`/`DROP`/etc. regardless of what SQL reaches
  it — verified by test, not just assumed.
- **A second, independent layer** (`ai/validation/sql_validator.py`)
  rejects unsafe SQL before execution: single-statement enforcement,
  forbidden-keyword scanning, unknown-table rejection. Zero LLM
  dependency, so it can't be prompted around.
- **Query limits enforced twice:** a Postgres-level `statement_timeout`
  (10s default) set on every connection, and an app-level row cap with
  automatic `LIMIT` injection plus truncation flagged in the response.
- **Errors are sanitized before reaching the user.** Streamlit's default
  behavior of showing a full traceback on an uncaught exception is
  overridden on every DB-dependent page — the real exception is logged
  for the operator, the user sees a short, non-technical message.
- **DB credentials are percent-encoded** before being embedded in the
  connection string, so a password containing a reserved character (`@`,
  `:`, `/`) can't be misparsed as part of the hostname.
- **The Explore Data page's only free-form-looking SQL interpolation**
  (`SELECT * FROM {table_name}`) uses a `table_name` sourced exclusively
  from a dropdown populated from the known schema object list — never
  from free text — so it isn't user-controlled input.

## Known limitations

- **The dataset is historical** (1996–1998, fixed). This is a deliberate
  demo-dataset constraint, not something a production deployment against
  live data would need.
- **Query History and Ask Data's conversation are session-scoped**, not
  persisted to a database — they reset on browser refresh / server
  restart. A real multi-user deployment would want these in a table.
- **No authentication/authorization layer.** DataPilot assumes a single
  trusted user per session; adding login would be a natural next step
  before any multi-tenant deployment.
- **LLM output quality depends on your chosen provider/model.** The
  automated test suite verifies the _pipeline_ deterministically via a
  scripted fake client — actual natural-language-to-SQL quality should
  be spot-checked with `scripts/smoke_test_llm.py` against your real
  provider.

## Testing

211 automated tests, all passing. Real LLM inference can't be tested
deterministically without burning API calls against non-deterministic
output, so responsibility is split deliberately:

- **Deterministic components** (SQL validation, schema retrieval,
  statistics, trend analysis, chart selection, result/data-quality
  checks) are tested directly against real inputs and outputs.
- **LLM-dependent components** (query understanding, SQL generation and
  correction, insight generation, multi-step planning, and the full
  orchestrators) are tested with a scripted `FakeLLMClient`
  (`tests/fakes.py`) that returns exact, controlled responses — proving
  prompt construction, JSON parsing, the retry loop, and every safety
  layer work correctly together, running against the **real** Postgres
  database. What this can't prove is real model output quality.
- **`streamlit.testing.v1.AppTest`** actually _runs_ every app page (not
  just imports it), with a `FakeLLMClient` seeded into session state.
  This caught a real bug during development (a page reading the wrong
  attribute path) that an import-only smoke test would have missed.
- **`scripts/smoke_test_llm.py`** is the complement to all of the above:
  it makes real calls to your configured provider so you can confirm
  actual NL→SQL quality end to end. Not part of the automated suite
  (costs real API credits).

```bash
pytest -v                              # expect: 211 passed
python scripts/smoke_test_llm.py       # live, requires a real API key
```

## Setup

Three ways to run DataPilot: **native** (Python + a locally installed
Postgres), **Docker** (simplest if you already have Docker), or use the
[live deployed instance](https://datapilot-project.streamlit.app/) directly.

### Native

Requirements: Linux/macOS with `sudo`/root, Python 3.10+, internet access
to GitHub (to fetch the dataset) and the Ubuntu package mirrors (to
install PostgreSQL if it isn't already installed).

```bash
# 1. Clone and enter the project
git clone https://github.com/Lakshay1905/DataPilot.git && cd DataPilot

# 2. Python dependencies
pip install -r requirements.txt

# 3. Environment file
cp .env.example .env
# Defaults already match what setup_db.sh creates, so no edits are
# required to run locally. Edit later to set a real LLM API key
# (ANTHROPIC_API_KEY, GEMINI_API_KEY, or OPENAI_API_KEY — matching
# whichever LLM_PROVIDER you set).

# 4. Provision the database (installs PostgreSQL if missing, creates
#    roles + database, downloads Northwind, loads it, applies indexes/
#    views/grants). Safe to re-run.
chmod +x scripts/setup_db.sh
sudo ./scripts/setup_db.sh
#   To wipe and reload from scratch: RESET_DB=1 sudo ./scripts/setup_db.sh
#   If port 5432 is already in use by another local Postgres/Docker
#   instance, run Postgres on a different port instead and set DB_PORT
#   in .env to match before running this script.

# 5. Run the data-foundation pipeline (connectivity check → metadata
#    extraction → data quality report)
python -m pipelines.run_phase1_pipeline

# 6. Run tests
pytest -v

# 7. (Optional, requires a real LLM API key) Try the full analysis engine live:
python scripts/smoke_test_llm.py

# 8. Launch the app
streamlit run app/Home.py
```

Expected result: `211 passed`, two new files under `data/processed/`,
and the app opening at http://localhost:8501.

### Docker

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
  matters if you connect to the DB directly from your host; the `app`
  container always reaches it internally at `db:5432` regardless.
- Data persists in two named Docker volumes across `docker compose down`
  / `up`. Use `docker compose down -v` to wipe everything and start fresh.
- Day-to-day: `docker compose up -d` to start in the background,
  `docker compose down` to stop (keeps data), `docker compose ps` to
  check status.

### Cloud deployment (how the live demo is hosted)

- **Database:** [Neon](https://neon.tech) (managed, serverless Postgres,
  free tier) — loaded the same way as native setup, just against a
  remote host with `DB_SSLMODE=require`.
- **App:** [Streamlit Community Cloud](https://share.streamlit.io),
  connected directly to this GitHub repo, main file `app/Home.py`.
  Secrets (DB credentials + LLM API key) are set via Streamlit Cloud's
  Secrets manager, which exposes them as real environment variables —
  `config/settings.py`'s `os.getenv()`-based config works unmodified.

## Development journey

Built in five phases, each with its own working, tested end state before
moving to the next:

1. **Data foundation** — dataset selection, PostgreSQL schema, indexes,
   analytical views, read-only role, metadata extraction, data-quality
   pipeline.
2. **AI query engine** — natural-language understanding, schema
   retrieval, SQL generation, SQL validation, execution with
   error-driven retry, conversational context.
3. **Analytics & insight engine** — descriptive statistics, trend
   analysis, automatic chart selection, grounded insight generation,
   data-quality-aware caveats, multi-step question decomposition.
4. **Application** — the Streamlit app: Overview, Ask Data, Explore
   Data, Query History, Data Quality, and AI/Query Details pages.
5. **Finalization & deployment** — error handling, performance
   (caching), security review, Docker + Docker Compose, and shipping the
   live deployment above (including fixing two real bugs surfaced only
   by deploying: an unescaped `@` in a DB password breaking connection-
   string parsing, and adding retry/backoff for transient LLM provider
   errors like rate limits).

Along the way, the automated test suite caught several real bugs before
they reached production — plural-keyword matching in schema retrieval,
CTE aliases misflagged as unknown tables by the SQL validator, a UI page
reading the wrong response attribute — each now permanently
regression-tested.
