# FinPulseAI

Multi-agent company health analysis built on SEC EDGAR filings, XBRL facts, and market data.

```
SEC EDGAR + XBRL ─┐                                   ┌─ MCP tools ─┐
                  ├─ Airflow ─> Snowflake RAW ─> dbt ─┤             ├─ LangGraph agents ─> FastAPI ─> Streamlit
yfinance prices ──┘           (MERGE)    staging/int/ └─────────────┘   (Research → Bull ∥ Bear
                                         fct_company_health              → Judge → Verifier)
                                                                          + RAG (XBRL/filing terms)
```

**Company universe:** AAPL, MSFT, COST, V, BA, DIS, PTON, CCL, CVNA, INTC, W, TGT

## Repo layout

| Path | What it does |
|---|---|
| `airflow/dags/filingpulse_ingestion.py` | DAG: extract SEC + yfinance in parallel → validate/cross-check → MERGE into Snowflake RAW |
| `airflow/dags/filingpulse/` | Extractors, validation, Snowflake loader, ticker config |
| `airflow/sql/create_raw_tables.sql` | DDL for RAW landing tables |
| `dbt/models/staging/` | One `stg_` model per raw table |
| `dbt/models/intermediate/` | `int_company_financials_joined` – filings + XBRL + prices on ticker |
| `dbt/models/marts/` | `fct_company_health` – ratios + `risk_language_delta`, with tests |
| `agents/` | LangGraph state, graph wiring, and the 5 agent nodes |
| `mcp_tools/` | `get_company_metrics`, `compare_companies`, `get_risk_language_diff` + MCP server |
| `rag/` | Corpus + index build + retriever for XBRL / filing terminology |
| `backend/` | FastAPI app exposing the MCP tools and the agent pipeline |
| `frontend/` | Streamlit UI: search, verdict display, follow-up chat |

## Setup

### 1. Prerequisites
- Docker + Docker Compose
- Python 3.11 (for running dbt / scripts locally)
- A Snowflake account with a database, warehouse, and role you can use
- An Anthropic or OpenAI API key

### 2. Environment
```bash
cp .env.example .env
# fill in every value in .env - never commit it
```
`SEC_EDGAR_USER_AGENT` must identify you with contact info (SEC requirement), e.g. `FilingPulse AI yourname@school.edu`.

### 3. Snowflake raw tables
Run `airflow/sql/create_raw_tables.sql` in a Snowflake worksheet (or SnowSQL).

### 4. Start the stack
```bash
docker compose up --build
```
- Airflow UI: http://localhost:8080
- Backend API docs: http://localhost:8000/docs
- Frontend: http://localhost:8501

### 5. dbt
```bash
cd dbt
python -m venv .venv && source .venv/bin/activate
pip install dbt-snowflake
set -a && source ../.env && set +a
dbt deps --profiles-dir .
dbt build --profiles-dir .     # runs models + tests
```

### 6. RAG index
```bash
python -m rag.ingest
```

## Status
Everything is scaffolding - look for `TODO` and `NotImplementedError` across the repo:
```bash
grep -rn "TODO\|NotImplementedError" --exclude-dir=.venv .
```

Suggested build order: raw DDL → extractors → DAG → dbt staging → intermediate → mart → MCP tools → agents → backend → frontend.
