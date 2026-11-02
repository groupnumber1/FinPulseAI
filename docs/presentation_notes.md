# Data engineering notes — presentation prep

Personal study notes covering the warehouse/data-engineering part of
FinPulseAI and the questions likely to come up when presenting it. Pairs with
[dimensional_model.md](dimensional_model.md) (the formal design doc) — this
file is the "why," in plain language, for talking through it live.

## 1. How the pipeline connects to Snowflake

- Auth is **key-pair (JWT)**, not a password. Some Snowflake trial accounts
  created via Google sign-up silently reject password auth even after
  `ALTER USER SET PASSWORD` — key-pair auth isn't affected by that, which is
  why we switched.
- The private key (`snowflake_rsa_key.p8`) lives at the **repo root**,
  gitignored (`*.p8` in `.gitignore`) — it's a credential, never committed.
- `docker-compose.yml` mounts it **read-only** into the Airflow container:
  `./snowflake_rsa_key.p8:/opt/airflow/snowflake_rsa_key.p8:ro`.
- `.env`'s `SNOWFLAKE_PRIVATE_KEY_PATH` is set to the **container path**
  (`/opt/airflow/...`), not a local Mac path — it only has to resolve inside
  the container, which is where `src/load/snowflake_loader.py` and dbt
  actually read it from.
- `src/load/snowflake_loader.py`: `_load_private_key()` parses the PEM key
  with `cryptography`, converts to DER PKCS8 bytes, and passes them into
  `snowflake.connector.connect(private_key=...)` — the connector signs a JWT
  with it internally.
- `dbt/profiles.yml` uses the same env vars (`env_var('SNOWFLAKE_...')`) so
  both the Airflow pipeline and dbt authenticate the same way.
- **Running dbt locally (outside Docker)**: `.env`'s key path is the
  container path, so override it for local dbt runs:
  `export SNOWFLAKE_PRIVATE_KEY_PATH="$(pwd)/snowflake_rsa_key.p8"` before
  `dbt run`/`dbt test`.

## 2. Teammate onboarding (pulling the repo fresh)

Git can't hand over credentials — `.env` and `*.p8` are gitignored on
purpose. A new teammate needs:

1. Clone the repo.
2. Get `snowflake_rsa_key.p8` **out-of-band** (never git, Slack, or email in
   the clear) and place it at the repo root.
3. Copy `.env.example` → `.env`, fill in the shared service-account values
   (same `SNOWFLAKE_ACCOUNT`/`USER`/`ROLE`/`WAREHOUSE`/`DATABASE`), own
   `SEC_EDGAR_USER_AGENT`. Leave `SNOWFLAKE_PRIVATE_KEY_PATH` as the
   container path — compose handles the rest.
4. `docker compose up -d` — works the same on Mac or Windows since the key
   file just needs to exist at the repo root; the mount path inside the
   container is identical either way.

## 3. Why Kimball (not Inmon, Data Vault, or one flat table)

| Approach | What it's for | Why not here |
|---|---|---|
| **Inmon** (normalized 3NF enterprise warehouse) | Large orgs, many departments sharing one central model | We're one team, two sources, 12 companies — no department-level reuse to justify full normalization |
| **Data Vault** (hubs/links/satellites) | Many unreliable, overlapping source systems; heavy audit/history requirements | We have two clean sources (SEC EDGAR, yfinance); nothing requires that level of change-tracking machinery |
| **One Big Table / flat denormalized** | Fast, simple queries | Breaks the moment two processes have different grains — you'd either duplicate quarterly data across every trading day, or can't join cleanly at all |
| **Kimball (star schema)** | Team/subject-area warehouses, query-first design | Matches our scale, and directly solves our one real hard problem: two business processes at different grains |

**One-line answer if asked directly:** Kimball is built for exactly this
shape of problem — a handful of well-understood business processes feeding
an analytics/agent layer — while Inmon and Data Vault solve problems
(enterprise-wide integration, high-churn/audit-heavy sourcing) we don't have.

Note: `fct_company_health` *is* a flat/OBT-style table — but it's built
deliberately as a convenience view **on top of** the star schema for the
agent layer, not as the warehouse design itself. That's a Kimball-native
pattern (a "query helper" layer sitting above the real grain-correct tables).

## 4. Why two fact tables, not one

Kimball's modeling process starts from **business processes**, not source
tables. We have two, at genuinely different grains:

| Business process | Grain |
|---|---|
| A company files a financial report | one row per company, per fiscal quarter (one per 10-Q / 10-K; 10-K rows hold the derived Q4) |
| A stock trades | one row per company, per trading day |

Kimball's first rule of fact-table design: **one grain per fact table**.
Forcing both into one table means repeating a quarter's financials on every
one of its ~63 trading days, which breaks `SUM()`/`COUNT()` — the table can
no longer answer "how many filings" or "total revenue" unambiguously.

So: `fct_company_financials` (one row per company per fiscal quarter) and `fct_daily_price` (one
row per trading day), sharing the same two dimensions — that sharing is what
makes it a coherent model (Kimball's "bus architecture") instead of two
unrelated tables.

## 5. Why `dim_company` is Type 1, not Type 2/3/4

Quick refresher on what each SCD type solves:

- **Type 1** — overwrite, no history kept.
- **Type 2** — new row per change + effective-date ranges, so you can ask
  "what was true as of date X."
- **Type 3** — one extra "previous value" column; tracks only one prior
  state.
- **Type 4** — current table + separate history table; used when a
  dimension changes *often* and a growing Type 2 table would slow down
  "give me current state" queries.

**Why Type 1 here:**

1. Nothing downstream ever asks "what was this company's ticker as of filing
   X" — no query needs historical versions of `dim_company`'s attributes.
2. Change frequency is ~zero: 12 hand-picked tickers over 5 years, no
   mergers or renames in the dataset.
3. Type 4's whole reason to exist — performance at scale — doesn't apply to
   a 12-row dimension.
4. Every SCD type beyond Type 1 adds columns (effective dates, current-flags)
   and join complexity. That's only worth paying for when something
   downstream actually needs the old value. Nothing does.

If the dataset had tickers changing, companies merging, or renames mid-
history, Type 2 would be the right call — that's just not this dataset.

## 6. Why `accession_no`/`form` live on the fact row (degenerate dimensions)

They have no descriptive attributes of their own (no name, category, or
anything else worth a lookup table) — Kimball calls this a **degenerate
dimension**. Standard practice: keep it on the fact table rather than create
a dimension table containing only a key.

## 7. Why one `dim_date`, joined twice (role-playing dimension)

`filed_date` and `period_end_date` on `fct_company_financials` are both just
calendar dates. Maintaining two physical date tables would duplicate ~3,000
rows for no benefit. One `dim_date`, joined under two different foreign keys
(`filed_date_key`, `period_end_date_key`) — a **role-playing dimension**.

## 8. What's actually built (dbt layers)

- **Staging** (`stg_sec_filings`, `stg_market_prices`, `stg_xbrl_facts`) —
  light renaming/type-casting straight off `RAW`.
- **Intermediate** (`int_xbrl_facts_dedup`, `int_quarterly_metrics`) — dedupes
  restated/comparative XBRL facts, pivots the long/EAV XBRL data into
  standardized quarterly metrics (handles concept aliasing across companies
  via the `standard_metric_map` seed, and derives missing quarters from
  cumulative year-to-date figures where a company only reports YTD).
- **Marts** (the star schema) — `dim_company`, `dim_date`,
  `fct_company_financials`, `fct_daily_price`, plus `fct_company_health` as
  the convenience view for the agent layer.
- **Tests**: 95 total (schema, uniqueness, referential integrity, and custom
  business-logic checks like "filed date must be after period end" and
  "derived quarters should match reported ones"). All passing against live
  Snowflake data for all 12 companies.

## 9. A real bug we hit and fixed (good "explain your reasoning" story)

`dim_date`'s date range was originally built only from filing dates and
trade dates. But SEC filings report **multi-year comparatives** — a single
2024 10-K's XBRL facts include values from 2018–2019 for year-over-year
comparison — so some `period_end` dates in the financial facts reached years
further back than any filing's own `filed_date`. The result: `dim_date`
didn't cover that range, so joins to it silently produced `NULL` date keys
for ~77 older rows, caught by a `not_null` dbt test.

**Fix:** pulled the date-spine's min/max bounds from `stg_xbrl_facts`
(`period_start`/`period_end`) as well, not just `stg_sec_filings`/
`stg_market_prices` — widened the dimension from ~1,855 days to ~2,947 days,
and the null/duplicate test failures disappeared.

This is a good one to mention if asked "what went wrong and how did you find
it" — it's a real example of a dbt test catching a correctness bug rather
than just a schema typo.
