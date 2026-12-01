# The dbt project, file by file

This is a full, theoretical walkthrough of everything under `dbt/` — what
each file is for, the actual problem it solves, and how it works. Pairs with
[project_walkthrough.md](project_walkthrough.md) (the pipeline overview) and
[dimensional_model.md](dimensional_model.md) (the star schema design).

> Written Nov 2, when the project had 12 companies and 95 tests. Added since
> (Nov 30: 18 models, 133 tests): news and risk-passage models
> (`stg_news`, `stg_risk_*`, `fct_company_news`, `fct_risk_factor_passages`),
> `int_fiscal_quarters` (fiscal labels), the usage-log mart `fct_usage_daily`,
> derived Q4 EPS and per-tag running totals in `int_quarterly_metrics`, and
> tests such as `assert_derived_q4_eps_is_plausible`. Each model's SQL has
> comments explaining it.

## What dbt is, conceptually

dbt (data build tool) lets you write a data transformation as a `SELECT`
statement — a **model** — and it handles everything else: creating the
table/view in the warehouse, figuring out the order to build things in (by
reading which models `ref()` which other models), and running automated
checks (**tests**) against the result. You never write `CREATE TABLE` or
manage dependency ordering by hand; you write SQL that describes *what* a
table should contain, and dbt figures out *how* and *when* to build it.

Everything in this project is organized into three layers, each one a
folder under `models/`, each one building only on the layer below it:

```
RAW (Snowflake, loaded by Airflow)
  → staging    (1:1 with a RAW table — rename, fix types, nothing else)
  → intermediate (dedup, pivot, business logic)
  → marts      (the final star schema — what everyone else queries)
```

## Project configuration

### `dbt_project.yml`

The project's root config. The important part is the `models:` block, which
sets a default **materialization** per folder — how dbt actually builds each
model in Snowflake:

```yaml
models:
  finpulseai:
    staging:
      +materialized: view      # Silver: light cleanup, cheap to recompute
      +schema: staging
    intermediate:
      +materialized: view      # Silver: joins/pivots, also cheap to recompute
      +schema: intermediate
    marts:
      +materialized: table     # Gold: the star schema the app/agents query
      +schema: marts
```

Staging and intermediate are **views** — just saved queries, re-executed
against RAW every time someone selects from them. That's fine because
they're not expensive and always reflect the latest RAW data with zero
extra storage. Marts are **tables** — actually materialized and stored — because
they're the thing queried repeatedly (by `fct_company_health`, and later by
agents), and a 316-row or 15,060-row table is cheap to store but expensive to
recompute from scratch on every single query.

### `profiles.yml`

How dbt connects to Snowflake. Every value comes from an environment
variable (`env_var('SNOWFLAKE_ACCOUNT')`, etc.) rather than being hardcoded,
so the same file works for every team member and in both Airflow and local
runs — only the environment differs, never the file:

```yaml
finpulseai:
  target: dev
  outputs:
    dev:
      type: snowflake
      account: "{{ env_var('SNOWFLAKE_ACCOUNT') }}"
      private_key_path: "{{ env_var('SNOWFLAKE_PRIVATE_KEY_PATH') }}"
      ...
```

Authentication is key-pair (JWT), matching `src/load/snowflake_loader.py` —
both dbt and the Python ingestion code authenticate the same way, with the
same private key.

### `packages.yml` / `package-lock.yml`

dbt has a package ecosystem like npm or pip. This project depends on one
package: [`dbt_utils`](https://github.com/dbt-labs/dbt-utils), which supplies
generic test macros used throughout (`unique_combination_of_columns`,
`date_spine`) so the project doesn't have to hand-write that SQL. `dbt deps`
reads `packages.yml` and installs the pinned version into `dbt_packages/`
(gitignored — every environment, including the Airflow container, runs
`dbt deps` itself rather than committing the downloaded package).

## Seeds — reference data that isn't "extracted," it's authored

A **seed** is a CSV file checked into the repo and loaded into the warehouse
as a table with `dbt seed`. It's for small, manually-curated reference data —
the opposite of the extracted SEC/yfinance data, which nobody hand-writes.

### `seeds/standard_metric_map.csv`

Solves a real, unavoidable problem: companies don't all use the same label
for the same financial concept. Apple reports revenue as
`RevenueFromContractWithCustomerExcludingAssessedTax`; another company might
use `Revenues` or `SalesRevenueNet`. Without this file, "get me every
company's revenue" would require per-company special-casing in every query.

Each row maps one `(taxonomy, concept, unit)` to one `metric_key` (e.g.
`revenue`), with a `priority` (lower wins, when a company reports more than
one matching concept for the same period) and a `match_type`:

- **`alias`** — a different name for the *same* measure; values should
  agree if a company reports more than one.
- **`fallback`** — a genuinely *different*, broader measure, used only when
  the preferred concept is missing (e.g. one company's equity figure
  including non-controlling interests, used only when the company doesn't
  report equity excluding them). Values are *expected* to differ here — this
  distinction is what lets `assert_no_alias_conflicts` (below) warn on real
  disagreements without false-alarming on fallback cases.

### `seeds/xbrl_fact_exclusions.csv`

A short, human-reviewed list of specific XBRL facts found to be *wrong in
the company's own filing* — not a data-quality rule, a manually verified
correction. Each row names one exact fact (by accession number, concept,
unit, and period) along with `reason` (what's wrong) and `reviewed_on` (when
a person checked it). `int_xbrl_facts_dedup` drops these before picking the
"latest" value for a period, so a known-bad tag doesn't win just because it
came from the most recent filing.

### `seeds/_seeds.yml`

The schema/test file for both seeds above — not a seed itself. This is the
same pattern used everywhere in the project: a `.sql` or `.csv` file holds
the data/logic, and an adjacent `_name.yml` documents its columns and
attaches tests. Notably, `xbrl_fact_exclusions` has a `relationships` test
requiring every `accession_no` in it to exist in `stg_sec_filings` — so a
typo'd accession number in a manually-written exclusion fails loudly instead
of silently excluding nothing.

## Staging — one model per RAW table, cleanup only

Staging models do exactly one thing: take a RAW table and make it usable,
with **no business logic**. Rename columns, fix types, pad identifiers. If
you're asking "should this transformation go in staging?", the test is:
would it be true regardless of what the data means? If yes, staging; if it
requires understanding the business meaning, it belongs in intermediate.

### `models/staging/_sources.yml`

Declares the four RAW tables as dbt **sources** — this is what makes
`source('raw', 'raw_market_prices')` resolve to
`FINPULSEAI.RAW.RAW_MARKET_PRICES` inside a staging model, and is what gives
dbt's lineage graph a starting point (RAW itself isn't built by dbt — it's
loaded by Airflow — so sources are how dbt knows "this table exists, I just
don't build it"). Also configures **freshness** checks (`warn_after: 7
days`) so `dbt source freshness` can catch a pipeline that's silently
stopped running.

### `models/staging/stg_market_prices.sql`

Renames yfinance's raw columns, and **casts prices from `FLOAT` to
`NUMBER(18,4)`** — RAW stores a value like `349.1199951171875` (floating-
point imprecision from the source), and fixed-point decimal is what you want
for money so two prices can be compared or subtracted exactly.

### `models/staging/stg_sec_filings.sql`

Renames filing metadata columns. The one real fix: **pads `cik` to 10
digits** (`lpad(cik, 10, '0')`). SEC's own canonical format is 10 digits
zero-padded (Apple = `0000320193`), but RAW stores it unpadded (`320193`) —
if this weren't fixed in one place, every downstream join on `cik` would
need to remember to pad it, and one that forgot would silently fail to
match.

### `models/staging/stg_xbrl_facts.sql`

Renames XBRL fact columns, and **derives `period_type`** (`instant`,
`quarter`, `ytd`, `annual`) by measuring the actual number of days between
`period_start` and `period_end` — not by trusting a label. This matters
because Costco's fiscal quarters are 12 weeks (not ~13), making a "quarter"
run up to ~90 days and a "6-month" figure fall at 167 days — classifying by
a fixed day-count threshold per label would misclassify Costco's periods.
Also renames SEC's `fiscal_year`/`fiscal_period` to `filing_fiscal_year`/
`filing_fiscal_period`, since those describe *which filing* a row came from,
not the period the value covers — a 2026 10-Q's prior-year comparative value
still carries `fiscal_year: 2026` in SEC's own data, which would mislead
anyone who used it to identify the value's actual period.

### The `_stg_*.yml` files

Each staging model's schema file: documents every column and attaches
tests. The recurring patterns: `not_null` on nearly everything (staging
should never silently produce a null in a column that's supposed to be
populated), `accepted_values` on enum-like columns (`ticker` must be one of
the 12, `form` must be `10-K`/`10-Q`, `unit` must be one of three values) so
a new, unexpected value gets caught immediately instead of silently flowing
downstream, and a grain-uniqueness test on each model declaring what "one
row" is supposed to mean (`[ticker, trade_date]` for prices, full natural
key for XBRL facts).

## Intermediate — where the real transformation logic lives

### `models/intermediate/int_xbrl_facts_dedup.sql`

Solves **restatement**: the same financial fact for the same period gets
reported again in later filings (as a prior-year comparative, or because the
company corrected an earlier number). Without deduplication, a simple
`SELECT` for "Apple's Q3 2024 revenue" could return several different rows.

The approach: drop any fact matching a manually-reviewed exclusion (see
`xbrl_fact_exclusions` above), then for every remaining
`(cik, taxonomy, concept, unit, period_start, period_end)` combination, keep
only the row from the **latest** filing (`row_number() ... order by
filed_date desc, accession_no desc`, keeping rank 1) — on the reasoning that
restatements exist specifically to correct earlier numbers, so the newest
value should win. Along the way it computes `reported_in_filings` (how many
filings mentioned this period at all) and `was_restated` (did they
disagree?) — not used for filtering, but surfaced as columns so a reviewer
can see which periods were ever restated.

### `models/intermediate/int_quarterly_metrics.sql`

The single most complex model in the project. It does three things:

1. **Maps concepts to standard metric names** by joining to
   `standard_metric_map`, picking the lowest-priority match per period when
   a company reports more than one matching concept (`qualify row_number()
   ... order by priority`).

2. **Splits by period type.** Balance-sheet metrics (`period_type =
   'instant'`) pass through unchanged — they're a snapshot at one date, there's
   no "quarterly" version to derive. Metrics already reported as a clean
   3-month figure (`period_type = 'quarter'`) also pass through unchanged.

3. **Derives missing quarters from cumulative totals.** Some companies only
   report *cumulative* year-to-date figures for some periods (every
   company's Q4, since many file only an annual 10-K rather than a Q4
   10-Q; some companies' cash flow only at 6-month/9-month marks). For
   these, the model uses `lag()` (partitioned by company and metric,
   ordered by period end) to find the *previous* cumulative figure covering
   an adjacent period, then **subtracts**: `this cumulative value - previous
   cumulative value = the missing quarter`. For example, Apple's FY2025 Q4
   revenue (not separately filed) = $416,161M annual − $313,695M nine-month
   = $102,466M. This is restricted to dollar amounts only (`unit = 'USD'`)
   — EPS is never derived this way, because share counts change during the
   year, so EPS figures don't simply add and subtract like dollar amounts
   do.

   When a quarter exists both as a directly reported figure *and* as
   something derivable from cumulative totals, the **reported value always
   wins** (`qualify row_number() ... order by is_derived`) — derivation is
   a fallback for when nothing was reported directly, not a replacement for
   real data. The gap between the two (when both exist) is kept as
   `reported_minus_derived`, which `assert_derived_quarters_match_reported`
   checks is close to zero — a real gap means a tagging error or
   restatement, not a bug in this logic (this is exactly how the project
   caught a real filing error: Intel tagged H1 2023 revenue with H1 2022
   dates in one 10-Q).

### The `_int_*.yml` files

Same pattern as staging's schema files — document columns, attach grain
tests (one row per `(cik, metric_key, period_end)` for quarterly metrics,
one row per `(cik, taxonomy, concept, unit, period_start, period_end)` for
the dedup model), plus a `relationships` test tying every `metric_key` back
to `standard_metric_map` so a code bug can't silently invent a metric name
that isn't in the lookup table.

## Tests that aren't attached to a single column (`tests/*.sql`)

dbt supports two kinds of tests: **generic tests** (reusable, parameterized,
attached via YAML — `not_null`, `unique`, `accepted_values`,
`relationships`, and dbt_utils's `unique_combination_of_columns`, all seen
above) and **singular tests** — a one-off `SELECT` that returns the rows
violating some rule; zero rows returned means the test passes. The five
files in `tests/` are all singular tests, each encoding a business rule that
doesn't fit the generic-test pattern:

- **`assert_filing_after_period_end.sql`** — a filing's `filed_date` must be
  on or after the `period_end_date` it reports on. A company genuinely
  cannot file a report about a quarter before that quarter has ended.
- **`assert_price_high_gte_low.sql`** — a trading day's high price can never
  be below its low. A basic sanity check on the market data.
- **`assert_no_alias_conflicts.sql`** (`severity: warn`) — when a company
  reports two *alias* concepts for the same metric and period (both meant to
  represent the same number), they should agree; if they don't, this surfaces
  it for a human to check the actual filing, rather than silently picking one
  by priority and hiding the discrepancy. Deliberately a warning, not a hard
  failure — the pipeline shouldn't halt over a data oddity that needs human
  judgment, not an automatic fix.
- **`assert_exclusions_match_a_fact.sql`** — every row in
  `xbrl_fact_exclusions` must match a real fact in `stg_xbrl_facts`. Without
  this, a typo in a manually-written exclusion (or a since-changed filing)
  would mean the exclusion silently does nothing — the bad value it was
  meant to suppress would quietly come back.
- **`assert_derived_quarters_match_reported.sql`** (`severity: warn`) — as
  described above, checks that `int_quarterly_metrics`' derived-from-
  cumulative-totals values are close to what was separately, directly
  reported, when both exist.

The `severity: warn` config on two of these is a deliberate choice: a hard
failure (the default) stops `dbt build` entirely, which is right for things
that indicate corrupted data (a filing dated before its own period, a stray
exclusion matching nothing). A warning is right for things that indicate a
*real-world oddity worth a human's attention* but aren't themselves broken
data — the pipeline keeps running either way.

## Marts — the star schema (file-by-file detail in `dimensional_model.md`)

The five files in `models/marts/` (`dim_company.sql`, `dim_date.sql`,
`fct_company_financials.sql`, `fct_daily_price.sql`,
`fct_company_health.sql`) and their per-model schema files (`_dim_company.yml`,
`_fct_company_financials.yml`, ...) are
covered in full in [dimensional_model.md](dimensional_model.md), including
the Kimball reasoning behind each table's grain and the diagrams. The short
version of what's worth repeating here: these are the only `table`
(not `view`) materializations in the whole project, because they're built
once per `run_dbt` and queried repeatedly afterward, by `fct_company_health`
itself and eventually by the agent layer — paying the compute cost once at
build time is cheaper than recomputing a join across four tables on every
query.

## Folders that exist but are currently empty

- **`analyses/`** — for ad-hoc compiled SQL you want dbt's `ref()`/`source()`
  templating for, but don't want built as a table. Unused so far.
- **`macros/`** — for custom Jinja macros (reusable SQL snippets). Unused so
  far; the project only uses macros from the `dbt_utils` package.
- **`snapshots/`** — for Type-2 slowly-changing-dimension tracking (see
  `dimensional_model.md`'s SCD discussion — this project doesn't need it,
  since `dim_company` is Type 1).

Each has a `.gitkeep` file only so the empty folder is tracked in git (git
doesn't track empty directories on its own).
