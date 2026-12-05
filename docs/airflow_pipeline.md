# Data pipeline (Airflow)

How data gets into the warehouse every weekday: what each Airflow task does,
the rules that keep a run safe to repeat, and the quirks of the source data.
The DAG is [src/dags/finpulseai_ingestion.py](../src/dags/finpulseai_ingestion.py);
what dbt builds from the loaded data is in
[dimensional_model.md](dimensional_model.md).

**In one paragraph.** One Airflow DAG, `finpulseai_ingestion`, runs eight
tasks. Three extract tasks pull SEC filings, prices and news in parallel; the
files are validated, merged into Snowflake `RAW`, and dbt rebuilds and tests
the star schema. A golden-facts gate then compares the warehouse with figures
copied by hand from the filings, and only if that passes are verdict cards
remade, for companies that filed something new.

## The DAG

```mermaid
flowchart LR
    SEC["extract_sec<br/>SEC EDGAR"] --> V
    MKT["extract_market<br/>Yahoo Finance"] --> V
    NEWS["extract_news<br/>Tavily"] --> V
    V["validate_and_cross_check"] --> L["load_to_snowflake<br/>MERGE into RAW"]
    L --> D["run_dbt<br/>dbt build"]
    D --> G["check_golden_facts<br/>gate"]
    G --> R["refresh_verdicts<br/>new filings only"]
```

Each task waits for the one before it, so a failure stops everything after
it: **bad data never reaches the cards**.

| Setting | Value | Why |
|---|---|---|
| `schedule` | `PIPELINE_SCHEDULE` in `.env`; on the server `30 22 * * 1-5` | Weekdays at 22:30 UTC (5:30 pm New York), after the market closes, so the day's price is final. Empty on laptops, so nothing runs by itself. |
| `catchup=False` | | Turning the DAG on doesn't run every missed day. |
| `max_active_runs=1` | | One run at a time. Two at once downloaded twice and could pay for the same cards twice (it happened once). |
| `retries: 2`, 1 minute apart | default for every task | Every task is safe to re-run, so brief network errors fix themselves. |
| `retries=0` | `check_golden_facts`, `refresh_verdicts` | A wrong number won't fix itself on a retry, and retrying the card step could pay twice. |
| `tickers` param | default: all 20 | Trigger with `{"tickers": ["AAPL"]}` to test one company. |

**How data moves between tasks.** Extract tasks write CSVs to
`data/raw/<run_id>/<TICKER>/` and pass only the **file paths** to the next
task (through XCom). A full run is too large to pass through Airflow's own
database.

**Timing.** A full run takes about 35–40 minutes, ~29 of them in
`extract_sec`, which downloads several 10-K documents per company while
staying under SEC's rate limit. A night without new filings costs $0 in Claude.

## 1. Extract

### `extract_sec`: SEC EDGAR

[src/extract/sec_edgar.py](../src/extract/sec_edgar.py) calls SEC's free APIs:

1. `company_tickers.json`: ticker → **CIK**, SEC's company ID (10 digits).
2. `submissions/CIK….json`: the filing list. We keep 10-Ks and 10-Qs from
   the last 5 years (~20 per company).
3. `companyfacts/CIK….json`: every XBRL figure the company reported, in long
   format (one row per concept, period and filing).
4. Each 10-K's HTML: **Item 1A Risk Factors**, found by its heading with
   BeautifulSoup and regular expressions, telling the real section apart from
   its table-of-contents line.

All SEC calls go through [src/extract/http_client.py](../src/extract/http_client.py):
a **User-Agent** with contact details (SEC requires it), a throttle that stays
**under 10 requests per second**, and retries with increasing waits.

**Risk passages** ([src/extract/risk_passages.py](../src/extract/risk_passages.py)):
the ~70,000-character risk section is split into passages of about 1,200
characters (roughly one risk each), repeated page headers are dropped, and
each passage is embedded with the local model `BAAI/bge-small-en-v1.5` (384
numbers, on the CPU, nothing sent out). The agents later search these by
meaning.

### `extract_market`: Yahoo Finance

[src/extract/market_data.py](../src/extract/market_data.py), with `yfinance`:
5 years of daily open, high, low, close, adjusted close and volume. Today's
partial bar is skipped until 4:30 pm New York time.

### `extract_news`: Tavily

[src/extract/news.py](../src/extract/news.py): one search per company per run,
plus up to two backup searches if too few stories pass the filters.

- Only an **allow-list** of established news sites.
- The headline must name the company; ambiguous tickers ("V", "W") are
  searched by name from the company registry, sometimes with context
  ("Target retailer").
- The same story on several sites is removed by meaning.
- Only headline, snippet, source, URL and date are kept, never whole articles.

**News never blocks the run.** No Tavily key: skipped. One company fails:
logged and skipped. The task fails only if every company fails, which means
the key or the plan is the problem.

### What one run extracts

Per company, 5 years:

| File (`data/raw/<run_id>/<TICKER>/`) | Rows | Key columns |
|---|---|---|
| `sec_filings.csv` | ~20 (5 × 10-K + 15 × 10-Q) | `accession_no`, `form`, `filed_date`, `period_of_report`, `primary_doc_url` |
| `xbrl_facts.csv` | ~550–800 | `concept`, `unit`, `value`, `period_start`, `period_end`, `fiscal_year`, `fiscal_period`, `accession_no`, `frame` |
| `risk_factors.csv` | ~5 (one per 10-K) | `accession_no`, `risk_text`, `content_hash` |
| `risk_passages.csv` | ~100 per 10-K | `accession_no`, `passage_no`, `passage_text`, `embedding` |
| `market_prices.csv` | ~1,255 trading days | `trade_date`, `open`, `high`, `low`, `close`, `adj_close`, `volume` |
| `news.csv` | up to 5 | `url`, `title`, `snippet`, `source`, `published_at` |

Every row also carries `source_url` and `extracted_at`.

## 2. Validate: `validate_and_cross_check`

[src/validate/validation.py](../src/validate/validation.py), before anything
touches the database:

- **Schema:** required columns present; key columns not null.
- **Coverage:** every requested company produced rows for every dataset.
- **Freshness:** the latest price is a recent trading day; the latest filing isn't too old.
- **Cross-checks** between files, e.g. prices cover the periods the filings report.

**Hard errors stop the run** (missing columns, no filings or prices). **Soft
issues are warnings** and the run continues. Example: Intel's empty risk-factor
file is a warning, because its 10-K has no standard "Item 1A" heading.

## 3. Load: `load_to_snowflake`

[src/load/snowflake_loader.py](../src/load/snowflake_loader.py) **MERGEs** the
CSVs into six tables in `RAW`: `RAW_SEC_FILINGS`, `RAW_XBRL_FACTS`,
`RAW_MARKET_PRICES`, `RAW_RISK_FACTORS`, `RAW_RISK_PASSAGES`, `RAW_NEWS`.

- **MERGE (upsert):** a row with the same key is updated, a new one inserted,
  never duplicated. The pipeline can run every day, or twice by mistake, and
  the tables stay correct (**idempotent**).
- One exception: a 10-K's risk passages are **deleted and re-inserted as a
  group**, because re-splitting the text can change the passage count.
- **RAW is an untouched copy** of the sources. If a transformation is wrong,
  fix the SQL and rebuild, with no new download.
- **Login by key pair**, not password: a private key file
  (`snowflake_rsa_key.p8`, git-ignored) and the least-privilege role
  `FINPULSEAI_PIPELINE`, which owns only `RAW` and the `ANALYTICS*` schemas
  ([src/load/create_pipeline_role.sql](../src/load/create_pipeline_role.sql)).

## 4. Transform: `run_dbt`

Runs `dbt deps`, then `dbt build --target <DBT_TARGET>`. `dbt build` builds
every model in dependency order and runs its tests straight after it; any
failed test fails the task. `dev` builds into a developer's own
`ANALYTICS_<NAME>_*` schemas; `prod` builds the shared `ANALYTICS_*` schemas
the live app reads, and runs only on the server, from `main`. What gets built
is in [dimensional_model.md](dimensional_model.md).

## 5. Gate: `check_golden_facts`

[evals/run_golden_facts.py](../evals/run_golden_facts.py) against
[evals/golden_facts.csv](../evals/golden_facts.csv), an **answer key** copied
by hand from each company's latest filing on sec.gov:

- **41 data facts**, mostly revenue and net income for the latest quarter,
  each with a 1% tolerance, the filing URL and a note;
- **20 rating rules**, one per company: which ratings are sensible
  (`rating_in`: Apple must be healthy or watch; `not_rating`: Boeing, with a
  net loss, must not be healthy).

The task checks the **warehouse** against the data facts. **One mismatch fails
the run** before any card is remade. It never retries, and it costs nothing
(no LLM, a few small queries). The rating rules and the "every number on a
card is grounded" check run against the saved cards, separately; reports are
in [docs/evals/](evals/).

**Why both dbt tests and golden facts?** dbt tests prove the data is
*consistent* (no duplicates, every key joins). Golden facts prove it is
*right* (it matches the filing). Data can be perfectly consistent and still
wrong, for example if a tag map picks the wrong XBRL concept.

## 6. Refresh: `refresh_verdicts`

[src/agents/refresh.py](../src/agents/refresh.py), for each company:

1. Find its latest filing with data, and the filing behind its newest saved card.
2. **Same filing: "unchanged", $0.** Most nights.
3. New filing, or no card yet: run the verdict pipeline and save a new card (~$0.02).

A **budget per run**, `VERDICT_REFRESH_BUDGET_USD` (default $0.30, about 12
cards); companies past it wait for the next run. One company failing doesn't
stop the others. Every card is kept in `FINPULSEAI.APP.AGENT_VERDICTS`, which
gives each company a rating history.

## 7. Running and watching it

| To | Do |
|---|---|
| Start locally | `docker compose up -d`, then http://localhost:8080 (user `airflow`) |
| Open the server's Airflow | `ssh -i ~/.ssh/finpulse-ec2.pem -N -L 8080:localhost:8080 ubuntu@3.13.187.212`, then http://localhost:8080. Never public. |
| Run now | Unpause `finpulseai_ingestion` and trigger it; optionally `{"tickers": ["AAPL"]}` |
| See why a task failed | Click the task → Logs. Validation warnings and dbt output are logged there. |
| After a server restart | Nothing: every container has `restart: unless-stopped`, so Airflow and the schedule come back by themselves. |

## Source data quirks

What the pipeline and dbt handle, and why some values are deliberately empty.

**Prices**
- Prices end at the last *completed* trading day (today is skipped until 4:30 pm ET).
- A bar with no price or volume (a halt, a bad tick) is dropped with a warning.

**XBRL facts**
- **Each filing repeats earlier periods** for comparison, and a 10-Q reports
  both 3-month and year-to-date figures. The unique key is
  `(cik, taxonomy, concept, unit, period_start, period_end, accession_no)`;
  `period_start` is empty for balance-sheet items (a point in time).
- **Restatements:** the same quarter can appear with a corrected value in a
  later filing; **the latest filing wins** (39 such periods, e.g. Peloton's Q1
  2021 operating income, −$13.7M restated to −$14.1M).
- **The same line item has different tags.** Apple: `RevenueFromContractWithCustomerExcludingAssessedTax`;
  others: `Revenues`. `standard_metric_map.csv` maps them, with a priority.
- **Q4 is derived** (annual − 9 months), always from the **same tag**: Nvidia,
  Tesla and Pfizer tagged the 9-month and annual totals differently in older
  years, and a dbt test checks it. Pfizer's derived Q4 2023 revenue is still
  $320M off its reported figure.
- **A company can change its SEC number.** ExxonMobil moved to CIK 2115436 in
  2026 with its 10-K history under the old one, so it was replaced by Chevron.
- **Debt is tagged four ways.** Most report `LongTermDebt` or noncurrent +
  current; Chevron one combined total; Netflix and J&J only
  `ShortTermBorrowings` for current debt (a last-resort tag, each case
  reviewed: `assert_short_term_borrowings_reviewed`). Caterpillar tags current
  maturities only by segment, so its **total debt is left unknown** rather
  than understated.
- **No operating income line** at Chevron, J&J and Pfizer, so operating margin is unknown.
- **Missing by design:** Target reports no total `Liabilities` (dbt derives
  Assets − Equity); Visa reports equity only including noncontrolling
  interest and has no single-class diluted EPS; Peloton tagged only the current
  part of long-term debt before FY2024 Q4.
- **SEC data can lag a filing** by weeks (Visa's 10-Q of 2026-07-29).
  Validation warns, and the agents are told the latest figures may be a
  quarter old.

**Risk factors**
- Item 1A ends at Item 1B, Item 2 or an Item 1C heading at the start of a
  line; a mid-sentence "see Item 1C" must not end it.
- Intel's recent 10-Ks have no "Item 1A" before the section body, so Intel has
  no risk text (a documented gap).
