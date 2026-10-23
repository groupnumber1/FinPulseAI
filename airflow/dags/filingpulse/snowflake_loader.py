"""Snowflake loading via MERGE (idempotent upserts, never plain INSERT).

TODO:
- Build a connection from env vars (SNOWFLAKE_ACCOUNT, _USER, _PASSWORD, _ROLE,
  _WAREHOUSE, _DATABASE, _RAW_SCHEMA). No credentials in code.
- For each batch:
    1. write rows into a temporary staging table (write_pandas)
    2. MERGE INTO raw.<table> USING <temp> ON <natural key>
       WHEN MATCHED THEN UPDATE ... WHEN NOT MATCHED THEN INSERT ...
- Natural keys (see airflow/sql/create_raw_tables.sql):
    raw_sec_filings    -> accession_no
    raw_risk_factors   -> accession_no
    raw_xbrl_facts     -> (cik, taxonomy, concept, unit, period_end, accession_no)
    raw_market_prices  -> (ticker, trade_date)
- Add _loaded_at timestamp column on every row.
"""


def get_connection():
    raise NotImplementedError


def merge_rows(table: str, rows: list[dict], key_columns: list[str]) -> int:
    """TODO: MERGE rows into RAW.<table>; return number of rows affected."""
    raise NotImplementedError
