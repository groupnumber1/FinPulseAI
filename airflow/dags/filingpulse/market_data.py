"""yfinance extraction helpers.

TODO:
- Download daily OHLCV for each ticker (yf.download or yf.Ticker(t).history).
- Normalize to rows: ticker, trade_date, open, high, low, close, adj_close, volume.
- Optionally capture shares outstanding / market cap for cross-checking against XBRL.
"""


def extract_prices(ticker: str, lookback_days: int) -> list[dict]:
    """TODO: return daily price/volume rows for one ticker."""
    raise NotImplementedError
