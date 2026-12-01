# Load: Snowflake RAW layer

This folder MERGEs the CSVs from `data/raw/<run_id>/<TICKER>/` into Snowflake's
`RAW` schema. It's the destination of the ingestion pipeline — everything
later (dbt staging → intermediate → marts) is built on top of these tables,
not on the CSVs. The four below are the core; `RAW_RISK_PASSAGES` (embedded
risk-text passages) and `RAW_NEWS` were added later. The other SQL files
create the app's roles, the saved-verdict table and the usage log.

| File | What it does |
|---|---|
| `create_raw_tables.sql` | DDL for the 6 RAW tables. Run once in a Snowflake worksheet before the first load. |
| `snowflake_loader.py` | `get_connection()` (from `SNOWFLAKE_*` env vars) + `merge_rows()` (generic MERGE/upsert, used by every RAW table) |

## Data model

```mermaid
erDiagram
    RAW_SEC_FILINGS {
        string accession_no PK
        string cik
        string ticker
        string company_name
        string form
        date filed_date
        date period_of_report
        string primary_doc_url
    }

    RAW_XBRL_FACTS {
        string cik
        string ticker
        string taxonomy
        string concept
        string unit
        number value
        date period_start "null for balance-sheet facts"
        date period_end
        integer fiscal_year
        string fiscal_period
        string form
        string accession_no FK
        string frame "SEC's canonical-value marker"
    }

    RAW_RISK_FACTORS {
        string accession_no PK
        string ticker
        date filed_date
        string risk_text
        string content_hash "skip reload if unchanged"
    }

    RAW_MARKET_PRICES {
        string ticker
        date trade_date
        float open
        float high
        float low
        float close
        float adj_close
        number volume
    }

    RAW_SEC_FILINGS ||--o{ RAW_XBRL_FACTS : "one filing reports many facts"
    RAW_SEC_FILINGS ||--o| RAW_RISK_FACTORS : "one 10-K has one Item 1A section"
    RAW_SEC_FILINGS }o--|| RAW_MARKET_PRICES : "joined later, on ticker + date"
```

(`source_url`, `extracted_at` and `_loaded_at` are on every table — see below —
and are omitted above to keep the diagram readable.)

### Grain and natural key

| Table | Grain (one row = ...) | Natural key (what `merge_rows()` matches on) |
|---|---|---|
| `RAW_SEC_FILINGS` | one SEC filing (a single 10-K or 10-Q) | `accession_no` — SEC's own unique filing ID |
| `RAW_XBRL_FACTS` | one reported number, for one concept, for one period, in one filing | `(cik, taxonomy, concept, unit, period_start, period_end, accession_no)` |
| `RAW_RISK_FACTORS` | the Item 1A risk-factors text of one 10-K | `accession_no` |
| `RAW_MARKET_PRICES` | one ticker's trading data for one day | `(ticker, trade_date)` |

### Why `RAW_XBRL_FACTS` is long, not wide

Instead of one row per filing with a column for `revenue`, `net_income`,
`assets`, etc., every reported value is its own row, with a `concept` column
naming which one it is. This matches how SEC actually publishes the data, and
is necessary because:
- **Companies report different concepts.** Visa doesn't report
  `StockholdersEquity`, Target doesn't report `Liabilities` — a wide table
  would need one column per concept across every company, mostly empty.
- **A filing reports the same concept for multiple periods** (e.g. a 10-Q's
  3-month vs. year-to-date revenue, ending on the same date) — a wide table
  can't hold both in one row.

Turning these long rows into one wide row per company-per-quarter (so dbt
*can* compute `current_assets / current_liabilities`) is the job of the next
phase (dbt staging → intermediate → marts), not this layer.

### This layer is intentionally "raw"

There's no `current_ratio` or `revenue_growth` column anywhere. These tables
mirror exactly what SEC and yfinance hand over, untouched except for the
tracking columns every table carries:
- `source_url`, `extracted_at` — added by the extractors, so any row can be
  traced back to where it came from and when
- `_loaded_at` — stamped by `merge_rows()` itself, so you can tell when a row
  last changed in Snowflake

Relationships (filing → its facts, filing → its risk text, company → its
prices on a date) are implicit, not enforced — Snowflake's `PRIMARY KEY` /
`FOREIGN KEY` are metadata only, not constraints the engine checks. The real
joins happen in SQL and later in dbt.

## MERGE, not INSERT

`merge_rows()` is one generic function used for all 4 tables: it stages a
batch into a temporary table, then `MERGE`s it into the target on the natural
key above, using `EQUAL_NULL` (NULL-safe equality) because
`xbrl_facts.period_start` is empty for balance-sheet facts. Re-running the
same data twice updates existing rows in place instead of duplicating them —
this is what makes re-triggering the DAG safe.
