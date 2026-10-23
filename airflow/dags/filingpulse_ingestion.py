"""FilingPulse AI ingestion DAG.

Flow:
    extract_sec (filings + XBRL) ─┐
                                  ├─> validate_and_cross_check ─> load_to_snowflake (MERGE)
    extract_market (yfinance) ────┘

The two extract branches run in parallel.

TODO:
- Decide schedule (daily after market close?) and catchup policy.
- Large payloads should NOT go through XCom - write to a temp file / object
  storage and pass paths, or extract+load per ticker. Decide on approach.
- Consider dynamic task mapping (.expand) over TICKERS for per-ticker parallelism.
"""
from datetime import datetime

from airflow.sdk import dag, task

from filingpulse.config import TICKERS


@dag(
    dag_id="filingpulse_ingestion",
    schedule="@daily",  # TODO: confirm schedule
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["filingpulse", "ingestion"],
)
def filingpulse_ingestion():

    @task
    def extract_sec(tickers: list[str]) -> dict:
        """TODO: call sec_edgar.extract_filings / extract_xbrl_facts / extract_risk_factors
        for each ticker; return references to the extracted data."""
        raise NotImplementedError

    @task
    def extract_market(tickers: list[str]) -> dict:
        """TODO: call market_data.extract_prices for each ticker."""
        raise NotImplementedError

    @task
    def validate_and_cross_check(sec: dict, market: dict) -> dict:
        """TODO: run validation.validate_* and validation.cross_check; fail on hard errors."""
        raise NotImplementedError

    @task
    def load_to_snowflake(validated: dict) -> None:
        """TODO: snowflake_loader.merge_rows into RAW_SEC_FILINGS, RAW_XBRL_FACTS,
        RAW_RISK_FACTORS, RAW_MARKET_PRICES."""
        raise NotImplementedError

    sec = extract_sec(TICKERS)
    market = extract_market(TICKERS)
    load_to_snowflake(validate_and_cross_check(sec, market))


filingpulse_ingestion()
