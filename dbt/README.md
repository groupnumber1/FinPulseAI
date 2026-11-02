# FinPulseAI dbt project

Turns the `RAW` tables loaded by Airflow into a tested Kimball star schema in
Snowflake. Design: [docs/dimensional_model.md](../docs/dimensional_model.md).

```mermaid
flowchart LR
    subgraph Bronze["RAW (Airflow)"]
        R1[raw_market_prices]
        R2[raw_sec_filings]
        R3[raw_xbrl_facts]
        R4[raw_risk_factors]
    end
    subgraph Silver["ANALYTICS_STAGING / _INTERMEDIATE"]
        S1[stg_market_prices]
        S2[stg_sec_filings]
        S3[stg_xbrl_facts]
        S4[stg_risk_factors]
        I1[int_xbrl_facts_dedup]
        I2[int_quarterly_metrics]
        I3[int_fiscal_quarters]
        I4[int_risk_factor_changes]
    end
    subgraph Gold["ANALYTICS_MARTS"]
        D1[dim_company]
        D2[dim_date]
        F1[fct_daily_price]
        F2[fct_company_financials]
        H[fct_company_health]
    end
    SEEDS[("seeds: standard_metric_map,<br/>xbrl_fact_exclusions,<br/>company_reference")]

    R1 --> S1 --> F1
    R2 --> S2 --> D1
    R3 --> S3 --> I1 --> I2 --> F2
    S2 --> I3 --> F2
    R4 --> S4 --> I4 --> F2
    SEEDS --> I1 & I2 & D1
    D1 & D2 --> F1 & F2
    F1 & F2 --> H
```

## Running it

From this folder, with the repo's `.env` filled in:

```bash
uv run --env-file ../.env dbt deps                      # first time: installs dbt_utils
uv run --env-file ../.env dbt build                     # everything: seeds, models, tests
uv run --env-file ../.env dbt build --select stg_xbrl_facts+   # one model + everything downstream
uv run --env-file ../.env dbt source freshness          # warns if RAW is > 7 days old
uv run --env-file ../.env dbt docs generate && uv run --env-file ../.env dbt docs serve   # lineage site
```

`profiles.yml` lives in this folder and reads every connection setting with
`env_var()`, so it contains no secrets and is committed.

### Dev vs prod

| Target | Builds into | Who / when |
|---|---|---|
| `dev` (default) | `ANALYTICS_<YOURNAME>_STAGING`, `_INTERMEDIATE`, `_MARTS`, `_SEEDS` | Each developer, any branch. Set `SNOWFLAKE_ANALYTICS_SCHEMA=ANALYTICS_<YOURNAME>` in `.env`. |
| `prod` | `ANALYTICS_STAGING`, `_INTERMEDIATE`, `_MARTS`, `_SEEDS` | Only from `main`: `dbt build --target prod` (later run by Airflow). |

Why: the team shares one Snowflake service login, so two people building
into the same schema silently replace each other's tables. Personal dev
schemas make that impossible; the shared schemas only ever hold what's on `main`.

## Layers

| Layer | Schema | Materialized | Rule |
|---|---|---|---|
| Staging (`stg_*`) | `ANALYTICS_STAGING` | view | One model per RAW table: rename, cast, standardize keys. No joins. |
| Intermediate (`int_*`) | `ANALYTICS_INTERMEDIATE` | view | Business logic: dedup, metric mapping, quarter derivation, fiscal labels. |
| Marts (`dim_*`, `fct_*`) | `ANALYTICS_MARTS` | table | The star schema the app and agents read. |
| Seeds | `ANALYTICS_SEEDS` | table | Reviewed reference data in CSV. |

## Data-quality decisions

Each of these came from profiling the actual data; the model that handles it
says so in its comments.

| Problem in the source | Decision | Where |
|---|---|---|
| Prices stored as FLOAT (`349.1199951171875`) | Cast to `NUMBER(18,4)` | `stg_market_prices` |
| CIK unpadded in RAW (`320193`) | Zero-pad to SEC's 10 digits so joins match | `stg_*` |
| 10-Qs mix 3-month and year-to-date values | Classify by length: <120 days quarter, ≤340 ytd, else annual (handles Costco's 12-week quarters) | `stg_xbrl_facts` |
| SEC `fiscal_year`/`fiscal_period` describe the filing, not the value | Renamed `filing_fiscal_*`; never used to identify a value's period | `stg_xbrl_facts` |
| Same period reported in many filings; 39 restated | Latest filing wins | `int_xbrl_facts_dedup` |
| Filing errors (Intel's Aug 2024 10-Q tagged H1 2023 values with H1 2022 dates) | Human-reviewed exclusions seed, with reason and date | `xbrl_fact_exclusions` |
| Same item under different concepts | Priority map; `alias` vs `fallback` match types | `standard_metric_map` |
| Equity incl. noncontrolling interests ≠ parent equity (Intel: $15.6B gap) | Fallback only (Visa), never an alias | `standard_metric_map` |
| `LongTermDebt` vs `LongTermDebtNoncurrent` differ by the current portion | Two separate metrics | `standard_metric_map` |
| Q4 never reported; cash flow only reported year-to-date | Quarter = cumulative value − previous cumulative value; reported beats derived | `int_quarterly_metrics` |
| EPS isn't additive across quarters | Never derived; Q4 EPS is NULL | `int_quarterly_metrics` |
| Disney mislabels FY2022 10-Qs as "FY"; Target names fiscal years by start year | Quarter from position since fiscal year end; year from 10-K labels | `int_fiscal_quarters` |
| Negative equity (Boeing, Wayfair, Peloton, Carvana) makes leverage ratios misleading | Debt-to-equity and ROE NULL when equity ≤ 0, with `has_negative_equity` flag | `fct_company_financials` |
| Missing data (Visa's latest 10-Q has no facts yet) | NULL, never 0; `metrics_reported` shows coverage | `fct_company_financials` |
| A ticker with prices but no filings would lose its prices (no company_key) | Include price-only tickers in the dimension, keyed by ticker until a CIK exists | `dim_company` |
| Risk Factors only appear in full in 10-Ks; some layouts can't be parsed (Intel) | Compare each 10-K with the company's prior one; `risk_language_delta` = word-count change, NULL when missing | `int_risk_factor_changes` |

## Cross-checks (warn-level tests)

These don't fail the build; they surface source problems for a person to review:

- `assert_no_alias_conflicts`: two alias concepts disagree for one period.
- `assert_derived_quarters_match_reported`: a reported quarter differs from the year-to-date arithmetic (found the Intel error).
- `assert_fiscal_quarter_matches_sec_label`: derived fiscal quarter differs from SEC's label.
- `assert_balance_sheet_balances`: assets ≠ liabilities + equity by more than 2%.

If one fires: open the `filing_url`, confirm the error in the filing, and add a
row to `seeds/xbrl_fact_exclusions.csv` with the reason.

## Known gaps

- Some companies tag cash and long-term debt with concepts the extractor doesn't pull yet (e.g. Target has no cash values, Intel has 6 of 19). Fix at ingestion (`src/extract/config.py`) and add the concept to `standard_metric_map.csv`.
- `RAW_RISK_FACTORS` fills on the first Airflow run with the Item 1A extractor (Mycline); re-enable its freshness check in `_sources.yml` after that run. Intel's recent 10-Ks don't parse (known layout gap), so Intel has no risk_language_delta.
- Shares outstanding is cover-page data (dated at filing, not quarter end) and isn't modeled yet.
