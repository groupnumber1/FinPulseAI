# FinPulseAI — how the project works

This explains the project from the ground up, for someone who has never seen
it before. No prior context assumed.

## What this project is

FinPulseAI explains the financial health of 20 US public companies in 8
sectors (the list is `dbt/seeds/company_reference.csv`) using three kinds of
public data:

1. **SEC filings** — the quarterly/annual reports (10-Q/10-K) every public
   company must file, including the structured financial numbers inside them
   (revenue, net income, assets, etc. — called **XBRL facts**) and the
   10-K's risk-factor text.
2. **Daily stock prices** — open/high/low/close/volume from Yahoo Finance.
3. **Recent news** — headlines and snippets from allow-listed news sites,
   via Tavily.

On top of that data sits an AI layer: you ask in plain English ("Is Boeing
financially healthy?") and get a **verdict card** (Healthy, Watch or At risk)
or a cited answer, with every number checked against the data in code. The
first half of this document is the **data engineering foundation**; the
second half ("Above the warehouse") is the AI, the API and the app.

## The pipeline, start to finish

```
SEC EDGAR ───┐
Yahoo Finance├──> Airflow DAG: extract ──> validate ──> load (RAW) ──> dbt build ──> golden facts ──> refresh verdict cards
Tavily news ─┘                                                         │
                                          star schema (marts) <────────┘
                                                 │
                      FastAPI backend (agents + read-only tools) ──> Streamlit app (chat, cards, voice)
```

Triggering the DAG once does the whole thing, start to finish: extraction,
validation, loading, and rebuilding the star schema are all steps in the
same Airflow DAG — there's no separate manual step to refresh the warehouse
after new data lands.

### Step 1 — Extraction (Airflow + Python)

An Airflow DAG called `finpulseai_ingestion` (in `src/dags/`) runs three
extraction tasks in parallel, for each company (all 20 by default, or a
`tickers` list given when you trigger it):

- **`extract_sec`** (`src/extract/sec_edgar.py`) — hits SEC's public REST
  APIs to pull a company's filing history (10-Ks and 10-Qs) and every XBRL
  financial fact ever reported in those filings. SEC's data is "long"
  format — one row per (company, financial concept, time period, filing) —
  not a ready-to-use table yet. It also downloads each 10-K's full document
  and extracts the **"Item 1A: Risk Factors"** section — the plain-English
  text where a company describes what could hurt its business — using
  BeautifulSoup + regex to find the real section heading and tell it apart
  from its entry in the table of contents. (10-Qs are skipped here: they
  only have to disclose *material changes* to risk factors, often just "no
  material changes," so there's rarely a full section to extract.)
  The risk text is then split into passages and embedded locally
  (`src/extract/risk_passages.py`, the free `BAAI/bge-small-en-v1.5` model),
  so the AI can search it by meaning.
- **`extract_market`** (`src/extract/market_data.py`) — pulls daily price
  history via the `yfinance` library.
- **`extract_news`** (`src/extract/news.py`) — recent news from Tavily,
  limited to an allow-list of news sites; a headline must name the company.

All three write their results as CSV files to `data/raw/<run_id>/<TICKER>/`.

### Step 2 — Validation (`src/validate/validation.py`)

Before anything touches the database, a `validate_and_cross_check` task
checks the CSVs: required columns present, no unexpected nulls, and some
cross-file sanity checks (e.g. does this company actually have price data
covering the period its filings claim to cover). Hard failures stop the
pipeline for that company; soft issues are logged as warnings.

### Step 3 — Load into Snowflake, RAW layer (`src/load/snowflake_loader.py`)

Validated CSVs get **merged** (upserted — insert new rows, update changed
ones, never duplicate) into six raw tables in Snowflake:
`RAW_SEC_FILINGS`, `RAW_XBRL_FACTS`, `RAW_MARKET_PRICES`,
`RAW_RISK_FACTORS`, `RAW_RISK_PASSAGES` and `RAW_NEWS`. These tables are a **straight copy** of what the
sources handed over — not yet organized for easy analysis.

Authentication to Snowflake uses a private/public key pair (not a password —
some Snowflake accounts don't support password login), configured via
environment variables in `.env`.

### Step 4 — Transform with dbt, three layers

[dbt](https://www.getdbt.com/) is a tool for writing SQL transformations as
version-controlled, testable "models." Everything from here on is SQL,
organized in `dbt/models/`, run against Snowflake. This step runs
automatically: the DAG's `run_dbt` task runs `dbt build` (which
builds every model in dependency order and runs its tests) right after
`load_to_snowflake` finishes, inside the same Airflow container — dbt is
installed there and the `dbt/` project is mounted in, so no one has to
remember to run it by hand.

- **Staging** (`stg_sec_filings`, `stg_market_prices`, `stg_xbrl_facts`,
  `stg_risk_factors`, `stg_risk_passages`, `stg_news`) —
  light cleanup of the raw tables: rename columns, fix data types, standardize
  identifiers (e.g. SEC's company ID padded to a consistent 10-digit format).
  One model per raw table, no business logic yet.

- **Intermediate** — the hard transformation work:
  - `int_xbrl_facts_dedup` removes duplicate/restated financial facts (the
    same quarter's revenue often gets reported again as a "comparative"
    figure in later filings — we want one clean answer, not five).
  - `int_quarterly_metrics` solves two real problems: (1) different
    companies use different accounting-standard names for the same concept
    (e.g. one company's "Revenues" is another's
    "RevenueFromContractWithCustomerExcludingAssessedTax") — a lookup table
    (`standard_metric_map` seed) maps all of these to one standard name per
    metric; (2) some companies only report *cumulative* year-to-date figures
    instead of a clean 3-month number for every quarter — this model derives
    the missing quarter by subtracting the previous cumulative figure, always
    of the same XBRL tag. Q4 EPS, which can't be subtracted, is derived from
    Q4 net income and the time-weighted Q4 share count.
  - `int_fiscal_quarters` labels every filing with its fiscal year and
    quarter (Apple's, Target's and Nvidia's years end in different months).

- **Marts** — the final, query-ready **star schema** (explained below).

For a full, file-by-file explanation of everything under `dbt/` — including
what each seed, model, schema file, and test actually does and why, with the
reasoning behind each design choice — see
[dbt_deep_dive.md](dbt_deep_dive.md).

### Step 5 — The star schema (the actual data warehouse)

This is designed using **Kimball dimensional modeling**, a standard
methodology for building query-friendly warehouses. Full reasoning is in
[dimensional_model.md](dimensional_model.md); the short version:

There are two different "business processes" being measured here, at two
different frequencies:

- A company **files a report** → one row per company per fiscal quarter (one per filing)
- A stock **trades** → one row per company per day (daily)

Because these happen at different frequencies, they get **two separate
fact tables** rather than being crammed into one (combining them would mean
repeating a quarter's financials on every one of its ~63 trading days, which
breaks basic aggregation).

**The tables:**

| Table | Grain (one row = ) | What's in it |
|---|---|---|
| `dim_company` | one company | ticker, display name, GICS sector, SEC company name and ID |
| `dim_date` | one calendar day | year/quarter/month, whether it was a trading day |
| `fct_company_financials` | one company, per fiscal quarter | revenue, net income, cash flow, assets, liabilities, equity, debt, cash, plus computed ratios (current ratio, debt-to-equity and quarterly ROE - empty when equity ≤ 0 - margins, YoY/QoQ growth) |
| `fct_daily_price` | one company, per trading day | open/high/low/close/adjusted close, volume, daily return |
| `fct_company_news` | one news story per company | headline, source, date, URL |
| `fct_risk_factor_passages` | one passage of a 10-K's risk factors | text and its embedding vector (for retrieval) |
| `fct_usage_daily` | one day per source (app or API) | questions asked, cost, latency, how many passed the number check |
| `fct_company_health` | one company (latest snapshot) | a convenience view: each company's latest quarter with data + its latest price and 1-year return, in one row — built so an AI agent (or anyone) can get a complete picture without writing a multi-table join |

### Step 6 — Automated tests

Every model has dbt tests attached — **133 in total**, including:
- Standard checks: no nulls in key columns, uniqueness, foreign keys valid
- Business-logic checks specific to this data: a filing's date must be
  after the period it reports on; a trading day's high price must be ≥ its
  low price; a derived quarterly figure should roughly match what was
  separately reported elsewhere.

All of them must pass for the run to continue. On Nov 30 they stopped two
real problems before any card used them: ExxonMobil's change of SEC number
(its quarters couldn't be labeled) and Q4 revenue that mixed two XBRL tags.

### Step 7 — Golden facts: an answer key from the SEC

`check_golden_facts` compares the warehouse with 61 figures copied by hand
from each company's latest 10-Q (`evals/golden_facts.csv`, each with its
filing URL). dbt tests check the data is *consistent*; this checks it is
*right*. A mismatch fails the run before any card is made.

### Step 8 — Refresh the verdict cards

`refresh_verdicts` (`src/agents/refresh.py`) remakes a company's card only
when it has filed something new, within a budget (`VERDICT_REFRESH_BUDGET_USD`,
default $0.30). Every card is kept in `APP.AGENT_VERDICTS`, which gives each
company a rating history.

## Above the warehouse: the AI, the API and the app

- **Verdict pipeline** (`src/agents/graph.py`, LangGraph, Claude Haiku):
  research (plain code collects the evidence) → a Bull and a Bear case in
  parallel → a Judge sampled 5 times and majority-voted (confidence = how many
  agreed) → a **Verifier in code** (`src/agents/verifier.py`) that checks every
  number on the card against the evidence. A card that fails is revised at
  most twice, then the run fails instead of showing wrong numbers. The rating
  rules (`src/agents/prompts/judge.md`) are tied to profit, cash flow and debt;
  recent news events (found with Tavily) appear as points with links, and can
  only make a rating more cautious.
- **Chat agent** (`src/agents/chat.py`): answers free questions with six
  read-only tools (`src/tools/warehouse.py`: snapshot, history, prices, risk
  search, news, company list) under a `SELECT`-only role; the model never
  writes SQL. Health questions return a verdict card; every answer's numbers
  and links are checked. The same tools are offered to outside AI clients
  through an MCP server (`src/tools/mcp_server.py`).
- **Backend** (`src/api/main.py`, FastAPI): the only part with secrets. Token
  sign-in, the daily spend cap, rate limits, a usage log of every question
  (`APP.USAGE_LOG`), and interactive docs at `/docs`.
- **Frontend** (`src/view/chat_app.py`, Streamlit): sign-in, the chat with
  cards, charts and rating history, voice input (Gradium speech-to-text), and
  Manage users for admins. It calls only the API (`src/view/api_client.py`).
- **Tests and evals**: 171 unit tests on every PR (GitHub Actions); golden
  facts; an 80-question chat test with a 15-attack red team
  (`evals/run_chat_eval.py`); results in `docs/evals/`.
- **Running it**: `docker compose up` starts Airflow, its database, the API
  and the app; the same setup goes on AWS EC2 for the demo.

## How to see it working yourself

```bash
# 1. Start the pipeline infrastructure
docker compose up -d

# 2. In the Airflow UI (localhost:8080), unpause and trigger
#    finpulseai_ingestion (optionally with config {"tickers": ["AAPL"]} to
#    test just one company). Wait for all eight tasks - extract_sec,
#    extract_market, extract_news, validate_and_cross_check,
#    load_to_snowflake, run_dbt, check_golden_facts, refresh_verdicts - to go
#    green. The star schema is rebuilt and tested, and the cards are made.
#    Then open the app at localhost:8501 and sign in.

# 3. Query the result in Snowflake
# select * from FINPULSEAI.ANALYTICS_<YOURNAME>_MARTS.FCT_COMPANY_HEALTH where ticker = 'AAPL';
# (your personal dev schema from .env; the shared ANALYTICS_MARTS is built from main with --target prod)
```

That last query returns one row with Apple's actual current revenue, net
income, margins, quarterly ROE, and latest stock price — proof the whole chain, from
raw SEC/Yahoo data to a clean analytical table, works end to end from a
single DAG trigger.

If you want to run dbt by hand instead (e.g. while iterating on a model,
without re-running the whole extraction):
```bash
set -a && source .env && set +a
export SNOWFLAKE_PRIVATE_KEY_PATH="$(pwd)/snowflake_rsa_key.p8"
uv run --project . dbt build --project-dir dbt --profiles-dir dbt
```

## What's not built yet

See [roadmap.md](roadmap.md) for the full list. The main open items:

- **Passage-level risk changes**: `risk_language_delta` measures how much a
  company's risk text changed between 10-Ks, but not which risks were added
  or removed.
- **Intel's risk text**: Intel's 10-K template doesn't mark Item 1A the way
  other filers do, so Intel has no risk passages (its card says so).
- **Caterpillar's total debt**: it tags its current maturities only by
  business segment, so its debt-to-equity is shown as unknown.

## Key design decisions, if you're wondering "why this way"

- **Why Snowflake key-pair auth instead of a password?** Some Snowflake
  trial accounts (created via Google sign-up) silently reject password
  login even after resetting it — key-pair auth isn't affected by that.
- **Why a star schema instead of one flat table?** See "two fact tables"
  above — different update frequencies can't share one table without
  breaking aggregation. (`fct_company_health` *is* a flat convenience table,
  but it's built on top of the proper star schema, not instead of it.)
- **Why dbt instead of writing SQL by hand?** Version-controlled models,
  automatic dependency ordering (dbt figures out it must build staging
  before intermediate before marts), and tests that run as part of the
  build — catches data-quality problems automatically instead of relying on
  someone noticing bad numbers downstream.
