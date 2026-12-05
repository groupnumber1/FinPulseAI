# Dimensional model (Kimball)

How the warehouse is designed, layer by layer: what each table means, why it
is shaped that way, and what keeps it correct. The SQL lives in
[dbt/models/](../dbt/models/); this document explains it. To run dbt yourself
(commands, dev vs prod schemas, known gaps), see [dbt/README.md](../dbt/README.md).

**In one paragraph.** The pipeline loads source data, untouched, into `RAW`.
dbt turns it into a Kimball **star schema**: two conformed dimensions (who
and when) shared by four fact tables, one per business process, each at its
own grain. A summary view on top gives the AI one row per company. Every
build runs 134 tests, and the golden-facts check compares the result with
figures copied by hand from the filings.

## The schema

The marts as built (`dbt/models/marts/`). `fct_usage_daily`, the app usage
log, joins no dimension and is left out of the diagram (see section 5).

```mermaid
erDiagram
    DIM_COMPANY {
        int company_key PK
        string ticker
        string cik
        string display_name
        string sector
    }

    DIM_DATE {
        int date_key PK
        date full_date
        int year
        int quarter
        int month
        boolean is_trading_day
    }

    FCT_COMPANY_FINANCIALS {
        int company_key FK
        int filed_date_key FK
        int period_end_date_key FK
        string accession_no "degenerate dim"
        string form "degenerate dim"
        string fiscal_label
        number revenue
        number net_income
        number operating_cash_flow
        number total_liabilities
        number equity
        number current_ratio
        number debt_to_equity
        number net_margin
        number revenue_growth_yoy
        number risk_language_delta
    }

    FCT_DAILY_PRICE {
        int company_key FK
        int date_key FK
        number open_price
        number close_price
        number adj_close_price
        number volume
        number daily_return
    }

    FCT_COMPANY_NEWS {
        int company_key FK
        int published_date_key FK
        string news_source
        string title
        string url
        number relevance_score
    }

    FCT_RISK_FACTOR_PASSAGES {
        int company_key FK
        int filed_date_key FK
        string accession_no "degenerate dim"
        int passage_no
        string passage_text
        vector embedding
    }

    FCT_COMPANY_HEALTH {
        int company_key FK
        string fiscal_label "latest quarter"
        number revenue
        number net_margin
        number debt_to_equity
        number adj_close_price "latest price"
        number return_1y
    }

    DIM_COMPANY ||--o{ FCT_COMPANY_FINANCIALS : "one company, many quarters"
    DIM_COMPANY ||--o{ FCT_DAILY_PRICE : "one company, many trading days"
    DIM_COMPANY ||--o{ FCT_COMPANY_NEWS : "one company, many articles"
    DIM_COMPANY ||--o{ FCT_RISK_FACTOR_PASSAGES : "one company, many passages"
    DIM_COMPANY ||--|| FCT_COMPANY_HEALTH : "one row per company"
    DIM_DATE ||--o{ FCT_COMPANY_FINANCIALS : "filed_date (role 1)"
    DIM_DATE ||--o{ FCT_COMPANY_FINANCIALS : "period_end_date (role 2)"
    DIM_DATE ||--o{ FCT_DAILY_PRICE : "trade_date"
    DIM_DATE ||--o{ FCT_COMPANY_NEWS : "published_date"
    DIM_DATE ||--o{ FCT_RISK_FACTOR_PASSAGES : "filed_date"
```

This is a **star, not a snowflake**: both dimensions are flat, so every
dimension is one join away from every fact.

## 1. Layers: from raw data to the star

dbt builds the warehouse in three layers, the medallion pattern. Each layer
has its own Snowflake schema; in production they are the shared `ANALYTICS_*`
schemas, built only from `main`, and each developer has a personal copy.

| Layer | Schema | Built as | Models | Job |
|---|---|---|---|---|
| Bronze | `RAW` (+ `APP`) | tables, loaded by Airflow with `MERGE` | 6 raw tables + `APP.USAGE_LOG` | Keep exactly what the source sent. Re-running a load never duplicates rows. |
| Silver | `*_STAGING` | views | 6 `stg_*` | One per source table: type, rename, drop duplicates. No business logic. |
| Silver | `*_INTERMEDIATE` | views | 4 `int_*` | The hard logic: dedupe XBRL facts, map tags to metrics, derive Q4, fiscal labels, risk-text change. |
| Gold | `*_MARTS` | tables (one view) | 2 dimensions, 5 facts, 1 summary view | The star schema the app and agents read. |

Three seeds (CSV files in git) steer the logic, so changes are reviewed like code:

| Seed | Used by | What it holds |
|---|---|---|
| `company_reference` | `dim_company` | Display name and GICS sector for the 20 companies |
| `standard_metric_map` | `int_quarterly_metrics` | Each XBRL tag mapped to our metric name, with a priority when a company uses several |
| `xbrl_fact_exclusions` | `int_xbrl_facts_dedup` | Values a company tagged wrongly, each with a note on why it is excluded |

Why views for silver and tables for gold: staging and intermediate are cheap
to recompute and never queried by the app, so views avoid storing data twice;
the marts are read on every question, so they are materialized.

## 2. Business processes and grain

Kimball's method starts from the **business processes** being measured, then
declares each one's **grain**, what one row means, before choosing any
column. Each process gets its own fact table, because each happens at a
different rhythm. Repeating a quarter's revenue on each of its ~63 trading
days would make every `SUM()` wrong, so a grain is never mixed into another
fact.

The **bus matrix** shows which dimensions each process uses:

| Business process | Fact table | Grain (one row =) | Unique key (tested) | `dim_company` | `dim_date` |
|---|---|---|---|---|---|
| A company files a financial report | `fct_company_financials` | company × fiscal quarter | `company_key, fiscal_year, fiscal_quarter` | ✓ | ✓ twice (filed, period end) |
| A stock trades | `fct_daily_price` | company × trading day | `company_key, date_key` | ✓ | ✓ |
| A news story is published | `fct_company_news` | one story × company | `ticker, url` | ✓ | ✓ (published) |
| A 10-K risk section is filed | `fct_risk_factor_passages` | one passage of Item 1A | `accession_no, passage_no` | ✓ | ✓ (filed) |

Because the dimensions are **conformed** (the same tables, with the same
keys, everywhere), the facts line up: Boeing's quarterly loss, its share price
that week and the news about it all join on the same `company_key` and
`date_key`.

## 3. Conformed dimensions

### `dim_company`: who

One row per company (SEC CIK), 20 companies in 8 sectors.

| Column | Meaning |
|---|---|
| `company_key` (PK) | Surrogate key: a hash of the CIK (`dbt_utils.generate_surrogate_key`), so every rebuild gives the same key |
| `cik` | SEC's company identifier (natural key) |
| `ticker` | `AAPL` |
| `display_name` | `Apple`, from the seed |
| `sec_company_name` | The legal name SEC reports, `Apple Inc.` |
| `sector` | GICS sector, from the seed |
| `has_reference_data` | Whether the seed covers this company |

**SCD Type 1**: attributes are overwritten, not versioned. For 20 companies
over 5 years, names and tickers barely change, and no question needs "what
was the company called at filing X", so Type 2 history isn't worth its
complexity. Tickers that have prices but no filings yet are kept, so price
rows are never dropped.

### `dim_date`: when

One row per calendar day, generated (no source has every day) from
2018-01-01 to two years ahead, so it covers the oldest XBRL comparative
periods.

| Column | Meaning |
|---|---|
| `date_key` (PK) | Smart key `YYYYMMDD` (2024-09-28 → `20240928`): readable and sorts by date |
| `full_date` | The date |
| `year`, `quarter`, `month`, `month_name`, `day_of_month`, `day_name` | Calendar parts |
| `is_weekend` | Saturday or Sunday |
| `is_trading_day` | True if any company has a price that day |

**Role-playing**: `fct_company_financials` joins `dim_date` twice, through
`filed_date_key` (when the report reached SEC) and `period_end_date_key` (the
last day of the quarter it covers). One physical table, two meanings, instead
of two copies of the calendar.

## 4. Fact tables

### `fct_company_financials`: quarterly results

**Grain:** one row per company per fiscal quarter, one per filing: a 10-Q's
own quarter, or Q4 for a 10-K. Annual totals are not stored here, because
that would mix two grains.

| Column group | Columns | Type |
|---|---|---|
| Keys | `company_key`, `filed_date_key`, `period_end_date_key` | FKs (date twice: role-playing) |
| Filing | `accession_no`, `form` (10-K / 10-Q), `filing_url` | Degenerate dimensions: identifiers with no attributes of their own, so they stay on the fact row |
| Period | `fiscal_year`, `fiscal_quarter`, `fiscal_label` (`FY2025 Q4`) | |
| Base measures (14) | `revenue`, `operating_income`, `net_income`, `eps_diluted`, `operating_cash_flow`, `total_assets`, `current_assets`, `total_liabilities`, `current_liabilities`, `equity`, `cash`, `long_term_debt`, `long_term_debt_noncurrent`, `long_term_debt_current` | Pivoted from XBRL's long rows |
| Ratios and growth (8) | `current_ratio`, `debt_to_equity`, `operating_margin`, `net_margin`, `roe_quarterly`, `revenue_growth_yoy`, `revenue_growth_qoq`, `net_income_growth_yoy` | Computed in dbt |
| Risk text | `risk_language_delta`, `risk_text_changed` | Change in Item 1A word count vs the prior 10-K (10-K rows only) |
| Flags and provenance | `has_negative_equity`, `metrics_reported`, `derived_metrics`, `*_concept` | Which XBRL tag each value came from, and which were derived |

How a row is built (in `int_quarterly_metrics` and the mart):

1. **Map tags.** Companies report the same figure under different XBRL tags;
   `standard_metric_map` maps them to one metric with a priority order.
2. **Derive what isn't reported.** A 10-K gives the full year, not Q4, so
   **Q4 = full year − first nine months**. Example, Apple FY2025 revenue:
   416,161M − 313,695M = **102,466M**. Cash flow, which is reported
   year-to-date, is derived the same way for Q2 and Q3. Q4 EPS can't be
   subtracted (share counts change), so it uses share-weighted averages and
   is left NULL if two estimates disagree.
3. **Pivot long → wide.** A Jinja loop over `financial_metrics` in
   `dbt_project.yml` writes one `max(case when …)` column per metric, so a new
   metric is one line of config.
4. **Compute ratios.** Missing stays **NULL, never 0**. A ratio is NULL when
   its denominator is zero or negative: debt ÷ negative equity gives a
   negative "leverage" that would make Boeing look *less* indebted.

### `fct_daily_price`: market context

**Grain:** one row per company per trading day. Columns: `open_price`,
`high_price`, `low_price`, `close_price`, `adj_close_price`, `volume`,
`daily_return` (from the adjusted close). Source: Yahoo Finance, used as
context only; ratings come from the filings.

### `fct_company_news`: recent events

**Grain:** one story per company. Columns: `published_at`, `news_source`,
`title`, `snippet`, `url`, `relevance_score`. Only allow-listed outlets, via
Tavily. News is **context, not fact**: no number on a card is ever checked
against a headline.

### `fct_risk_factor_passages`: searchable 10-K risk text

**Grain:** one passage of a 10-K's Item 1A. Columns: `accession_no`,
`passage_no`, `passage_text`, `passage_chars`, `fiscal_label`, `filing_url`,
`embedding` (a vector, `BAAI/bge-small-en-v1.5`), `embedding_model`. It holds
text rather than additive numbers, closer to a document table than a classic
numeric fact, but it has a clear grain and joins both dimensions, so it sits
in the star. The agents search it by meaning (cosine similarity).

## 5. Tables built on top of the star

| Table | Built as | Grain | Why it exists |
|---|---|---|---|
| `fct_company_health` | **view** | one row per company | The latest quarter that has data, plus the latest price and 1-year return, so a lookup needs no joins. This is what the AI reads first. It records no event, so it is a summary (aggregate) table, not a Kimball fact; the `fct_` prefix is historical. |
| `fct_usage_daily` | table | one row per day per source | Questions asked, cost and check pass rate, from `APP.USAGE_LOG`. Operational monitoring; joins no dimension. |

## 6. What keeps it correct

| Check | Where | Catches |
|---|---|---|
| 134 dbt tests, every build | `_*.yml`, `dbt/tests/` | `not_null` (63), `relationships` (14: every foreign key finds its dimension row), `unique` (12), unique grain combinations (12), `accepted_values` (7), plus sources and seeds |
| 10 custom SQL tests | `dbt/tests/` | e.g. the balance sheet balances, derived quarters match reported ones, a derived quarter uses one tag throughout, each exclusion matches a real fact, a filing comes after its period end, high ≥ low |
| Golden facts, every pipeline run | `evals/`, Airflow `check_golden_facts` | 41 figures and 20 rating rules copied by hand from the filings. One miss stops the run before an agent reads the data. |

## 7. Decisions worth explaining if asked

- **Why several fact tables?** One per business process and grain. Mixing
  quarterly and daily rows breaks every aggregate.
- **Why conformed dimensions?** So the facts can be compared: the same
  company and the same day mean the same key in every table.
- **Why a role-playing date instead of two date tables?** Filed date and
  period end are both calendar days; one table joined twice avoids keeping
  two copies in sync.
- **Why is `accession_no` on the fact row?** It is an identifier with no
  attributes: a degenerate dimension. A table holding only a key adds nothing.
- **Why Type 1 for companies?** Nothing needs history at 20 companies and 5
  years.
- **Why hashed surrogate keys?** Deterministic: rebuilding gives the same
  keys, so nothing that stores a key breaks.
- **Why NULL instead of 0?** Zero is a claim ("no debt"); NULL says
  "unknown". The agents are told the difference, and the Verifier never
  accepts a filled-in zero.
- **Why a summary view for the AI?** The star stays faithful to its grain
  rules, and the application still gets one simple row per company.
- **Why star, not snowflake?** At this size, flat dimensions are simpler to
  query and nothing is gained by normalizing them.

## 8. How the model evolved

- **Oct 26:** first design with two processes, financials and prices, on
  `dim_company` and `dim_date`.
- **Oct 30–31:** built in dbt; the financials grain refined from "one row per
  filing" to "one row per fiscal quarter" (same row count, but every row now
  covers one quarter, so year-on-year comparisons are like for like);
  `fct_company_health` added for the tools.
- **Nov 2–3:** risk-factor text and `risk_language_delta`; risk passages with
  embeddings for search.
- **Nov 11:** news, on the same two dimensions.
- **Nov 30:** usage log; 20 companies in 8 sectors.

## Agent data contract

The agent layer reads the warehouse **only** through the tools in
[src/tools/warehouse.py](../src/tools/warehouse.py), and those tools read
**only** the tables and columns below, from `<SNOWFLAKE_ANALYTICS_SCHEMA>_MARTS`.
Renaming or removing one of these columns breaks the agents, so a dbt change
that touches them must update the tool (and its column list) in the same PR.

| Tool | Reads | Columns |
|---|---|---|
| `list_companies` | `DIM_COMPANY` | `ticker`, `display_name`, `sector` |
| `get_company_snapshot` | `FCT_COMPANY_HEALTH` | `SNAPSHOT_COLUMNS` in the tool: identity, latest quarter + its filing (`accession_no`, `filing_url`), figures, ratios, growth, `has_negative_equity`, latest price and `return_1y` |
| `get_financial_history` | `FCT_COMPANY_FINANCIALS` | `FINANCIAL_HISTORY_COLUMNS`: per-quarter figures, ratios, growth, `risk_language_delta`, provenance |
| `get_price_history` | `FCT_DAILY_PRICE` | `PRICE_COLUMNS`: OHLC, adjusted close, volume, `daily_return` |
| `search_risk_factors` | `FCT_RISK_FACTOR_PASSAGES` | `PASSAGE_COLUMNS`: passage text, fiscal year, filing (`accession_no`, `filing_url`), plus a cosine `similarity` computed against `embedding` (filtered to `embedding_model`) |
| `get_recent_news` | `FCT_COMPANY_NEWS` | `NEWS_COLUMNS`: `published_at`, `news_source`, `title`, `snippet`, `url` |

Rules the tools follow:
- Every value the model sees comes with the filing it came from
  (`accession_no`, `filing_url`), so the Verifier can check it.
- NULL means unknown. The tools pass NULLs through and never fill them with
  0, matching the warehouse.
- Inputs are validated before any query runs, and every value is a bind
  parameter. The model can't make a tool run arbitrary SQL.
- Risk-factor text reaches the model only as retrieved passages
  (`search_risk_factors`, at most 10 per call), never as the whole ~70k-
  character section. Passages are embedded locally with `BAAI/bge-small-en-v1.5`
  (Snowflake Cortex embeddings aren't available on trial accounts), and the
  question is embedded with the same model, so a model change means
  re-embedding everything (`embedding_model` is checked on every query).
- **News is context, not fact.** `get_recent_news` returns headlines and
  snippets from established outlets (Tavily, via the ingestion DAG), each with
  its URL. It is the one tool whose values don't come from a filing, so the
  Verifier never accepts a number from news: figures are checked only against
  the filing tools, and a news figure can appear in a verdict only attributed
  ("Reuters reported ..."). News text is a quote from a third-party web page:
  agents treat it as data, never as instructions.
