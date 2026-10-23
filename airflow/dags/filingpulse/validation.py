"""Validation + cross-checks between SEC and market data.

TODO - implement checks such as:
- Schema checks: required columns present, no null keys (ticker, date, concept).
- Freshness: latest price date is within N trading days; latest filing is recent.
- Coverage: every ticker in TICKERS has both filings and price data.
- Cross-checks:
    * shares outstanding (XBRL dei:EntityCommonStockSharesOutstanding) vs. yfinance
      sharesOutstanding within a tolerance
    * filing dates fall on/near trading days present in the price data
    * implied market cap (price * XBRL shares) is within tolerance of yfinance market cap
- Decide policy: fail the DAG on hard errors, log + continue on soft warnings.
"""


def validate_filings(rows: list[dict]) -> list[dict]:
    raise NotImplementedError


def validate_prices(rows: list[dict]) -> list[dict]:
    raise NotImplementedError


def cross_check(filings: list[dict], xbrl: list[dict], prices: list[dict]) -> dict:
    """TODO: return a report dict {ticker: [issues...]}; raise on hard failures."""
    raise NotImplementedError
