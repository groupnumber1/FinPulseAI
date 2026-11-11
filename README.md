# FinPulseAI

Company financial-health analysis built on **SEC EDGAR filings, XBRL financial facts, and daily market data**.

**Current phase: warehouse modeling.** An Airflow pipeline pulls SEC and Yahoo Finance data for 12 companies, validates it, and loads it into Snowflake raw tables (239 filings, ~8,000 XBRL facts, ~15,000 price rows, idempotent MERGEs). A dbt project then turns those raw tables into a tested Kimball star schema (Bronze → Silver → Gold): 13 models, 3 seeds and 102 data tests, all passing. See [dbt/README.md](dbt/README.md). Later phases (MCP tools, agents, API, UI) build on the Gold tables.

**Docs:** [project walkthrough](docs/project_walkthrough.md) (start here) · [dimensional model](docs/dimensional_model.md) (star schema design) · [dbt/README.md](dbt/README.md) and [dbt deep dive](docs/dbt_deep_dive.md) (the warehouse layer) · [roadmap](docs/roadmap.md) (what's left, by phase)

**Company universe:** AAPL, MSFT, COST, V, BA, DIS, PTON, CCL, CVNA, INTC, W, TGT

---

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        SEC["SEC EDGAR API<br/>company_tickers · submissions · companyfacts"]
        YF["Yahoo Finance<br/>(yfinance)"]
        TV["Tavily news search"]
    end

    subgraph Airflow["Airflow DAG: finpulseai_ingestion"]
        direction LR
        ES["extract_sec<br/>filings + XBRL facts<br/>+ 10-K risk factors"]
        EM["extract_market<br/>daily OHLCV"]
        EN["extract_news<br/>recent stories"]
        VAL["validate_and_cross_check"]
        LOAD["load_to_snowflake<br/>(MERGE)"]
        DBT["run_dbt<br/>(dbt deps + dbt build)"]
        ES --> VAL
        EM --> VAL
        EN --> VAL
        VAL --> LOAD
        LOAD --> DBT
    end

    subgraph Local["data/raw/&lt;run_id&gt;/&lt;TICKER&gt;/"]
        CSV1[sec_filings.csv]
        CSV2[xbrl_facts.csv]
        CSV4[risk_factors.csv]
        CSV3[market_prices.csv]
        CSV5[news.csv]
    end

    subgraph Snowflake["Snowflake"]
        subgraph RAW["RAW schema"]
            T1[RAW_SEC_FILINGS]
            T2[RAW_XBRL_FACTS]
            T3[RAW_RISK_FACTORS]
            T4[RAW_MARKET_PRICES]
            T5[RAW_NEWS]
        end
        subgraph DBTL["dbt: staging → intermediate → marts"]
            STAR["Star schema<br/>dim_company · dim_date<br/>fct_company_financials · fct_daily_price"]
            OBT["fct_company_health<br/>(one row per company)"]
            STAR --> OBT
        end
    end

    SEC -- "User-Agent header<br/>≤ 8 req/s, retries" --> ES
    YF --> EM
    ES --> CSV1 & CSV2 & CSV4
    TV --> EN
    EM --> CSV3
    EN --> CSV5
    CSV1 & CSV2 & CSV3 & CSV4 & CSV5 -.-> VAL
    LOAD --> T1 & T2 & T3 & T4 & T5
    DBT -.-> DBTL
    T1 & T2 & T3 & T4 & T5 --> STAR
    OBT --> NEXT["Next: MCP tools → agents → API → UI<br/>(docs/roadmap.md)"]

    classDef todo stroke-dasharray: 5 5;
    class NEXT todo;
```

The dashed box is not built yet.

### Pipeline steps

| Step | Task | What it does | Status |
|---|---|---|---|
| 1a | `extract_sec` | Looks up each ticker's CIK, pulls 10-K / 10-Q filing metadata (last 5 years), flattens XBRL facts for the concepts the ratios need, and extracts each 10-K's Item 1A risk-factor text | ✅ Done. Risk factors work for 11 of 12 tickers; Intel's 10-K layout is a documented gap |
| 1b | `extract_market` | Pulls 5 years of daily open / high / low / close / adj close / volume from yfinance. Runs in parallel with 1a | ✅ Done |
| 1c | `extract_news` | One Tavily news search per company (last 7 days, 15 established outlets, 1 credit each), plus up to two backup searches when fewer than 3 stories survive the filters; keeps up to 5 stories whose headline names the company, one per story, and logs a warning when a company gets none. Needs `TAVILY_API_KEY` in `.env`; without it the task skips news, and a failed search never blocks the filings | ✅ Done |
| 2 | `validate_and_cross_check` | Schema, coverage and freshness checks, plus a cross-check between the SEC and market data per ticker | ✅ Done (the share-count / market-cap tolerance checks are still TODO) |
| 3 | `load_to_snowflake` | MERGEs (upserts) the CSVs into the RAW tables, so re-runs never duplicate rows | ✅ Done and verified against a live Snowflake account - needs key-pair auth set up (see **Snowflake setup** below) and the `SNOWFLAKE_*` values in `.env` |
| 4 | `run_dbt` | Runs `dbt deps` + `dbt build --target $DBT_TARGET` (default `dev`, i.e. your personal schemas), which rebuilds staging → intermediate → marts and runs every test | ✅ Done |

Extract tasks write CSVs to disk and pass only the file paths to the next task, because a full run is too large for Airflow's XCom.

---

## Repo layout

```
finpulseai/
├── Dockerfile                  # Airflow 3.1 image + ingestion packages
├── docker-compose.yml          # Airflow + its Postgres metadata DB
├── pyproject.toml / uv.lock    # Python dependencies for local dev + Streamlit
├── .env.example                # copy to .env and fill in
├── data/                       # (gitignored) Airflow logs + extracted CSVs
├── docs/
│   ├── project_walkthrough.md  # the whole pipeline, for newcomers
│   ├── dimensional_model.md    # Kimball star schema design
│   ├── dbt_deep_dive.md        # every dbt file explained
│   └── roadmap.md              # remaining work, by phase
├── dbt/                        # warehouse layer: staging -> intermediate -> marts (see dbt/README.md)
└── src/
    ├── dags/
    │   └── finpulseai_ingestion.py   # the DAG
    ├── extract/
    │   ├── config.py           # tickers, filing forms, lookback windows, XBRL concepts
    │   ├── sec_edgar.py        # CIK map, filings, XBRL facts, 10-K risk factors
    │   ├── market_data.py      # yfinance daily prices
    │   ├── http_client.py      # SEC requests: User-Agent, rate limit, retries
    │   ├── provenance.py       # source_url / extracted_at / content_hash columns
    │   └── storage.py          # writes CSVs to data/raw/<run_id>/<TICKER>/
    ├── validate/
    │   └── validation.py       # schema, coverage, freshness checks + cross-check
    ├── load/
    │   ├── create_raw_tables.sql   # Snowflake RAW table DDL
    │   └── snowflake_loader.py     # MERGE loader
    └── view/
        └── app.py              # Streamlit viewer
```

---

## Setup

### 1. Prerequisites
- **Docker Desktop**, with at least 6 GB of memory (Settings → Resources)
- **uv**, only for the Streamlit viewer: `brew install uv`
- A **Snowflake** account (needed for the load step - the DAG runs without it, but `load_to_snowflake` will fail)

### 2. Environment
```bash
cp .env.example .env
```
Fill in at least:
```
SEC_EDGAR_USER_AGENT=FinPulseAI your.name@northeastern.edu
AIRFLOW_POSTGRES_USER=airflow
AIRFLOW_POSTGRES_PASSWORD=any-local-password
```
SEC requires the User-Agent to identify you with an email, and blocks requests without one. For news, also set `TAVILY_API_KEY` (a free key from app.tavily.com; keep pay-as-you-go off). Never commit `.env`.

For the load step, see **Snowflake setup** below before filling in the `SNOWFLAKE_*` values - auth is key-pair, not a password.

### 3. Start Airflow
```bash
docker compose up --build -d
```
- UI: http://localhost:8080. Log in with `airflow` / `airflow` (change via `AIRFLOW_ADMIN_USER` / `AIRFLOW_ADMIN_PASSWORD` in `.env`).
- Stop: `docker compose down`. Logs: `docker compose logs -f airflow`.
- **Changed `.env`?** Run `docker compose up -d --force-recreate airflow`. A container keeps the environment it was created with, so `docker compose restart` does not pick up new values (a key added later, such as `TAVILY_API_KEY`, stays unset and the DAG skips news).

### 4. Run the pipeline

The DAG is manual-only for now (`schedule=None`). In the UI, unpause `finpulseai_ingestion` and click **Trigger**.

**Test with one company first**, by setting the `tickers` param in the trigger form to:
```json
["AAPL"]
```
Leave the default to run all 12. From the command line:
```bash
docker compose exec airflow airflow dags trigger finpulseai_ingestion --conf '{"tickers": ["AAPL"]}'
docker compose exec airflow airflow dags trigger finpulseai_ingestion            # all 12
```

Output goes to `data/raw/<run_id>/<TICKER>/`. With Snowflake set up (step 5) all four tasks finish green and the data lands in Snowflake - confirmed for AAPL alone and for all 12 tickers, with a re-run producing identical row counts (no duplicates). Without Snowflake credentials, `extract_sec`, `extract_market` and `validate_and_cross_check` still go **green**, and only `load_to_snowflake` fails, with a clear "missing Snowflake env var" error rather than a crash.

### 5. Snowflake setup (for the load step)

Authentication is **key-pair, not a password**. This isn't just a preference - on trial accounts created via Google/SSO sign-up, Snowflake accepts a password being *set* via `ALTER USER ... SET PASSWORD`, but then silently rejects it at login (both from a script and from Snowflake's own plain username/password login page). Key-pair auth isn't affected by that restriction, and is the standard way to connect a service/script to Snowflake anyway.

1. **Create a database, warehouse, and the RAW tables.** In a Snowflake worksheet:
   ```sql
   CREATE DATABASE IF NOT EXISTS FINPULSEAI;
   CREATE WAREHOUSE IF NOT EXISTS FINPULSEAI_WH WITH WAREHOUSE_SIZE = 'XSMALL' AUTO_SUSPEND = 60 AUTO_RESUME = TRUE;
   ```
   Then paste and run the full contents of [src/load/create_raw_tables.sql](src/load/create_raw_tables.sql) (with `FINPULSEAI` selected as the active database).

2. **Generate a key pair** (run on your Mac, from the repo root):
   ```bash
   openssl genrsa -out snowflake_rsa_key.pem 2048
   openssl pkcs8 -topk8 -inform PEM -outform PEM -in snowflake_rsa_key.pem -out snowflake_rsa_key.p8 -nocrypt
   openssl rsa -in snowflake_rsa_key.pem -pubout -out snowflake_rsa_key.pub
   rm snowflake_rsa_key.pem
   ```
   `snowflake_rsa_key.p8` (the private key) never leaves your machine - it's gitignored, like `.env`.

3. **Create a dedicated service account** for the pipeline (don't use your personal login - a `TYPE = SERVICE` user is also how Snowflake expects automated/script access to be set up). In a worksheet:
   ```sql
   CREATE USER IF NOT EXISTS FINPULSEAI_SVC
     TYPE = SERVICE
     DEFAULT_ROLE = ACCOUNTADMIN
     DEFAULT_WAREHOUSE = FINPULSEAI_WH
     COMMENT = 'Service account for the FinPulseAI Airflow pipeline';

   GRANT ROLE ACCOUNTADMIN TO USER FINPULSEAI_SVC;
   ```
   Then register the public key - paste the output of `grep -v -- "-----" snowflake_rsa_key.pub | tr -d '\n'` into:
   ```sql
   ALTER USER FINPULSEAI_SVC SET RSA_PUBLIC_KEY='<paste the public key here>';
   ```
   Confirm it actually took before moving on:
   ```sql
   DESC USER FINPULSEAI_SVC;
   ```
   Check `HAS_KEYPAIR` is `true` - it's easy to accidentally re-run an old tab/statement that "succeeds" against the wrong user and silently does nothing.

4. **Fill in `.env`:**
   ```
   SNOWFLAKE_ACCOUNT=<ORGNAME-ACCOUNTNAME, from Snowflake's "Account Details" page>
   SNOWFLAKE_USER=FINPULSEAI_SVC
   SNOWFLAKE_PRIVATE_KEY_PATH=/absolute/path/to/finpulseai/snowflake_rsa_key.p8
   SNOWFLAKE_PRIVATE_KEY_PASSPHRASE=
   SNOWFLAKE_ROLE=ACCOUNTADMIN
   SNOWFLAKE_WAREHOUSE=FINPULSEAI_WH
   SNOWFLAKE_DATABASE=FINPULSEAI
   SNOWFLAKE_ANALYTICS_SCHEMA=ANALYTICS
   ```
   `SNOWFLAKE_PRIVATE_KEY_PATH` is the key's location **on your machine** (used by dbt and local scripts). Inside the Airflow container, `docker-compose.yml` mounts `./snowflake_rsa_key.p8` at `/opt/airflow/snowflake_rsa_key.p8` and overrides the variable to that path, so keep the key at the repo root. Quote any value containing spaces (e.g. `SEC_EDGAR_USER_AGENT="FinPulseAI you@school.edu"`).

5. **Sanity-check the connection** before triggering the DAG:
   ```bash
   docker compose exec airflow python -c "
   import sys; sys.path.insert(0, '/opt/airflow/src')
   from load.snowflake_loader import get_connection
   conn = get_connection()
   print(conn.cursor().execute('select current_database(), current_role()').fetchone())
   "
   ```

### 6. Build the warehouse with dbt
```bash
uv sync                                    # installs dbt-snowflake
cd dbt
uv run --env-file ../.env dbt deps         # installs dbt_utils (first time only)
uv run --env-file ../.env dbt build        # seeds + models + tests, in dependency order
```
Run dbt from inside `dbt/`; `--env-file ../.env` supplies the Snowflake connection (dbt reads it via `env_var()` in `dbt/profiles.yml`). Details in [dbt/README.md](dbt/README.md).

**Everyone builds into their own schemas.** Set `SNOWFLAKE_ANALYTICS_SCHEMA=ANALYTICS_<YOURNAME>` in your `.env`; the default `dev` target then builds into `ANALYTICS_<YOURNAME>_STAGING` / `_INTERMEDIATE` / `_MARTS` / `_SEEDS`. The shared `ANALYTICS_*` schemas are production and are built only from `main` with `dbt build --target prod`. (We share one Snowflake login, so without this, whoever ran dbt last overwrote the other person's tables.)

### 7. Streamlit viewer (optional)
```bash
uv sync
uv run streamlit run src/view/app.py
```
Opens at http://localhost:8501.

### Adding a company

Every company is one row in [dbt/seeds/company_reference.csv](dbt/seeds/company_reference.csv); the pipeline, the dbt models, the agent tools and the apps all read the list from there ([src/extract/companies.py](src/extract/companies.py)).

1. **Add a row:** `ticker`, `display_name` (the name people and headlines use, e.g. `Nvidia`) and the GICS `sector`. Leave the `news_*` columns empty unless the name is a common word: `news_query` adds context to the first news search ("Target retailer"), `news_quoted_name` is the name the backup searches put in quotes, `headline_names` lists the names a headline may use ("Disney" for Walt Disney), and `news_exclude` drops headlines that use the name for something else ("price target").
2. **Run the tests:** `uv run python -m unittest discover tests`. A duplicate ticker, a missing name or a broken pattern fails here.
3. **Load it:** trigger the DAG for just that ticker, e.g. `{"tickers": ["NVDA"]}`. It pulls 5 years of filings, XBRL facts, prices, risk factors and news, and dbt rebuilds the marts. The SEC CIK is looked up automatically.
4. **Check the validation warnings** in the run's log. Companies tag XBRL differently; a concept that's missing or mistagged may need a row in `standard_metric_map.csv` or `xbrl_fact_exclusions.csv`.

Nothing else changes: the tools accept the new ticker, and the agents and apps list it. Long-running processes read the list when they start, so restart the Streamlit apps and the MCP server after adding a row (Airflow re-reads it on every task).

### 8. Warehouse tools over MCP (agent layer)

The agents read the warehouse only through six read-only tools in [src/tools/warehouse.py](src/tools/warehouse.py): `list_companies`, `get_company_snapshot`, `get_financial_history`, `get_price_history`, `search_risk_factors` and `get_recent_news`. News is context for the agents, never a source of checked numbers. The last one does semantic search over 10-K risk-factor passages: the pipeline splits each 10-K's Item 1A into ~1,200-character passages, embeds them locally (`fastembed`, `BAAI/bge-small-en-v1.5`, CPU only), and stores them as `VECTOR` columns in Snowflake, where the similarity ranking runs. [src/tools/mcp_server.py](src/tools/mcp_server.py) serves them over MCP (stdio):
```bash
uv run python src/tools/mcp_server.py
```
To use them from an MCP client (Claude Code, Claude Desktop, an agent), register this server:
```json
{ "mcpServers": { "finpulseai-warehouse": {
    "command": "uv", "args": ["run", "python", "src/tools/mcp_server.py"],
    "cwd": "/absolute/path/to/finpulseai" } } }
```
It reads Snowflake settings from `.env`. Every result carries the filing it came from (`accession_no`, `filing_url`). Which columns the tools may read is the agent data contract in [docs/dimensional_model.md](docs/dimensional_model.md#agent-data-contract).

For least privilege, run [src/load/create_app_role.sql](src/load/create_app_role.sql) once as `ACCOUNTADMIN`, then set `SNOWFLAKE_APP_ROLE=FINPULSEAI_APP_RO` in `.env`. The tools then connect with SELECT on the marts only.

Tests (no Snowflake needed; the queries are mocked): `uv run python -m unittest discover tests`

Retrieval check (live Snowflake): `uv run --env-file .env python evals/retrieval_eval.py`. It runs 11 questions with known answers, and a question passes when a relevant passage is in the top 3.

---

## Data produced

One full run covers 12 tickers × 5 years:

| File | Rows per ticker | Key columns |
|---|---|---|
| `sec_filings.csv` | ~20 (5 × 10-K + 15 × 10-Q) | `accession_no`, `form`, `filed_date`, `period_of_report`, `primary_doc_url` |
| `xbrl_facts.csv` | ~550–800 | `concept`, `unit`, `value`, `period_start`, `period_end`, `fiscal_year`, `fiscal_period`, `accession_no`, `frame` |
| `market_prices.csv` | ~1,255 trading days | `trade_date`, `open`, `high`, `low`, `close`, `adj_close`, `volume` |

Every row also carries `source_url` and `extracted_at`.

**Things to know about price data:** prices end at the last *completed* trading day. During market hours, Yahoo returns today as a half-finished day (price so far, partial volume), so the extractor skips today's row until 4:30 pm ET.

**Things to know about XBRL data:**
- **Each filing repeats earlier periods.** A 10-K also restates the previous years for comparison, and a 10-Q reports both the 3-month and the year-to-date figures ending on the same date. The unique key is therefore `(cik, taxonomy, concept, unit, period_start, period_end, accession_no)`.
  - `period_start` is empty for balance-sheet items such as Assets, which are measured at a single point in time rather than over a period.
  - `frame` (e.g. `CY2024Q3I`) is set only on SEC's single canonical value for each period. It's useful for de-duplicating in dbt.
- **Companies tag the same line item differently.** Apple reports revenue as `RevenueFromContractWithCustomerExcludingAssessedTax`, while others use `Revenues`. The config includes the common aliases, and dbt will pick one per company.
- **Some concepts are missing by design.**
  - Target doesn't report a total `Liabilities` figure; it can be derived as Assets − Equity.
  - Visa reports equity only as `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest`, not plain `StockholdersEquity`.
  - Visa has several share classes, so it doesn't report the single-class `EntityCommonStockSharesOutstanding` or `EarningsPerShareDiluted` concepts we pull.
- **Latest Visa 10-Q (filed 2026-07-29):** SEC's companyfacts has no facts tagged with its accession number for our concepts yet. Validation should flag filings like this.

---

## Next steps

The full plan (tools, retrieval, agents, evaluation, app, hardening) is tracked by phase in [docs/roadmap.md](docs/roadmap.md). The immediate items:

1. Run the DAG once (all 12 tickers) to load the new cash/debt concepts and the first Item 1A risk-factor text; `run_dbt` then rebuilds the warehouse. Afterwards, re-enable freshness for `raw_risk_factors` in `dbt/models/staging/_sources.yml`
2. Merge `Data-Engineering` into `main`, then build the shared schemas from `main` with `dbt build --target prod`
3. Passage-level filing-change detection (new / modified / removed risk disclosures) and the RAG index on `stg_risk_factors`
4. Share-count / market-cap tolerance cross-checks in `validate/validation.py` (needs `yf.Ticker(t).info`)
5. Decide the production schedule (e.g. daily after market close)

Find remaining stubs with:
```bash
grep -rn "TODO\|NotImplementedError" src/
```
