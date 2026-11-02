# FinPulseAI — how the project works

This explains the project from the ground up, for someone who has never seen
it before. No prior context assumed.

## What this project is

FinPulseAI analyzes the financial health of 12 public companies (AAPL, MSFT,
COST, V, BA, DIS, PTON, CCL, CVNA, INTC, W, TGT) using two kinds of public
data:

1. **SEC filings** — the quarterly/annual reports (10-Q/10-K) every public
   company must file, including the structured financial numbers inside them
   (revenue, net income, assets, etc. — called **XBRL facts**).
2. **Daily stock prices** — open/high/low/close/volume from Yahoo Finance.

The eventual goal (not yet built) is an AI agent layer that can answer
questions like "is this company financially healthy?" by reasoning over this
data. Everything built so far is the **data engineering foundation** that
agent layer will sit on: getting real financial data from the internet into
a clean, well-structured warehouse that's fast and simple to query.

## The pipeline, start to finish

```
SEC EDGAR API ──┐
                ├──> Airflow DAG: extract ──> validate ──> load to Snowflake RAW ──> run dbt ──> Star schema ──> (future: AI agents)
Yahoo Finance ──┘
```

Triggering the DAG once does the whole thing, start to finish: extraction,
validation, loading, and rebuilding the star schema are all steps in the
same Airflow DAG — there's no separate manual step to refresh the warehouse
after new data lands.

### Step 1 — Extraction (Airflow + Python)

An Airflow DAG called `finpulseai_ingestion` (in `src/dags/`) runs two
extraction tasks in parallel, for each of the 12 companies:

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
- **`extract_market`** (`src/extract/market_data.py`) — pulls daily price
  history via the `yfinance` library.

Both write their results as CSV files to `data/raw/<run_id>/<TICKER>/`.

### Step 2 — Validation (`src/validate/validation.py`)

Before anything touches the database, a `validate_and_cross_check` task
checks the CSVs: required columns present, no unexpected nulls, and some
cross-file sanity checks (e.g. does this company actually have price data
covering the period its filings claim to cover). Hard failures stop the
pipeline for that company; soft issues are logged as warnings.

### Step 3 — Load into Snowflake, RAW layer (`src/load/snowflake_loader.py`)

Validated CSVs get **merged** (upserted — insert new rows, update changed
ones, never duplicate) into four raw tables in Snowflake:
`RAW_SEC_FILINGS`, `RAW_XBRL_FACTS`, `RAW_MARKET_PRICES`, and
`RAW_RISK_FACTORS`. These tables are a **straight copy** of what the
sources handed over — not yet organized for easy analysis.

Authentication to Snowflake uses a private/public key pair (not a password —
some Snowflake accounts don't support password login), configured via
environment variables in `.env`.

### Step 4 — Transform with dbt, three layers

[dbt](https://www.getdbt.com/) is a tool for writing SQL transformations as
version-controlled, testable "models." Everything from here on is SQL,
organized in `dbt/models/`, run against Snowflake. This step runs
automatically: the DAG's last task, `run_dbt`, runs `dbt build` (which
builds every model in dependency order and runs its tests) right after
`load_to_snowflake` finishes, inside the same Airflow container — dbt is
installed there and the `dbt/` project is mounted in, so no one has to
remember to run it by hand.

- **Staging** (`stg_sec_filings`, `stg_market_prices`, `stg_xbrl_facts`) —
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
    the missing quarter by subtracting the previous cumulative figure.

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
| `fct_company_health` | one company (latest snapshot) | a convenience view: each company's latest quarter with data + its latest price and 1-year return, in one row — built so an AI agent (or anyone) can get a complete picture without writing a multi-table join |

### Step 6 — Automated tests

Every model has dbt tests attached — **95 in total**, including:
- Standard checks: no nulls in key columns, uniqueness, foreign keys valid
- Business-logic checks specific to this data: a filing's date must be
  after the period it reports on; a trading day's high price must be ≥ its
  low price; a derived quarterly figure should roughly match what was
  separately reported elsewhere.

All 95 currently pass against live data pulled from the real APIs.

## How to see it working yourself

```bash
# 1. Start the pipeline infrastructure
docker compose up -d

# 2. In the Airflow UI (localhost:8080), unpause and trigger
#    finpulseai_ingestion (optionally with config {"tickers": ["AAPL"]} to
#    test just one company). Wait for all five tasks - extract_sec,
#    extract_market, validate_and_cross_check, load_to_snowflake, run_dbt -
#    to go green. That's it; the star schema is already rebuilt and tested.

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

- **`fct_company_financials.risk_language_delta`** (how much a company's risk
  language changed between filings) — the underlying text is now extracted
  into `RAW_RISK_FACTORS` (see Step 1 and Step 3 above; verified working for
  11 of the 12 companies — Intel's own 10-K template doesn't mark the
  section the same way other filers do, a known gap, not a crash), but the
  mart column that would compute a year-over-year difference from it hasn't
  been built yet.
- **A real pipeline schedule** — the DAG currently only *starts* when
  manually triggered (`schedule=None`); once triggered, everything through
  the star-schema rebuild is automatic (see Step 4), but nothing kicks off
  that trigger on its own yet (e.g. daily after market close).
- **The AI agent layer** — the original project vision includes a
  multi-agent system (research → bull case → bear case → judge) that reads
  from `fct_company_health` and similar tables to produce an actual
  financial-health assessment. None of that exists yet; everything above is
  the foundation it will be built on.
- **Backend API / frontend UI** — not started; deferred until the agent
  layer exists and there's something worth displaying.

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
