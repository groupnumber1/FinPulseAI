"""Shared config for the ingestion DAG."""

# Initial company universe. Keep in sync with any downstream filters/seeds.
TICKERS = [
    "AAPL", "MSFT", "COST", "V", "BA", "DIS",
    "PTON", "CCL", "CVNA", "INTC", "W", "TGT",
]

# TODO: decide on the filing types to pull (10-K, 10-Q, 8-K?) and how far back.
FILING_FORMS = ["10-K", "10-Q"]
LOOKBACK_YEARS = 5

# TODO: decide on the yfinance history window for the initial backfill vs. daily runs.
PRICE_LOOKBACK_DAYS = 365 * 5
