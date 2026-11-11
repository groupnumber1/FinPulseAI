"""yfinance daily price/volume extraction.

TODO (later, for validation cross-checks): capture shares outstanding / market
cap from yf.Ticker(t).info to compare against XBRL dei:EntityCommonStockSharesOutstanding.
"""
import logging
import time
from datetime import date, datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

import yfinance as yf

from extract.provenance import with_provenance

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
MARKET_TZ = ZoneInfo("America/New_York")
# NYSE closes 16:00 ET; wait a bit for Yahoo to publish the final bar.
FINAL_BAR_AFTER = dtime(16, 30)


def _last_complete_trade_date() -> date:
    """Today's bar is only final after the close - during market hours Yahoo
    returns a partial day (price so far, partial volume)."""
    now = datetime.now(MARKET_TZ)
    return now.date() if now.time() >= FINAL_BAR_AFTER else now.date() - timedelta(days=1)


def extract_prices(ticker: str, lookback_days: int) -> list[dict]:
    """Daily OHLCV rows for one ticker: ticker, trade_date, open, high, low,
    close, adj_close, volume."""
    start = (date.today() - timedelta(days=lookback_days)).isoformat()

    # Yahoo occasionally rate-limits or returns an empty frame; retry a few times.
    history = None
    for attempt in range(MAX_RETRIES):
        try:
            history = yf.Ticker(ticker).history(start=start, interval="1d", auto_adjust=False, actions=False)
            if not history.empty:
                break
            logger.warning("%s: yfinance returned no rows (attempt %d/%d)", ticker, attempt + 1, MAX_RETRIES)
        except Exception as e:  # yfinance raises a mix of its own and requests errors
            logger.warning("%s: yfinance error (attempt %d/%d): %s", ticker, attempt + 1, MAX_RETRIES, e)
        time.sleep(2 ** attempt)

    if history is None or history.empty:
        raise RuntimeError(f"No price data from yfinance for {ticker} since {start}")

    # Yahoo sometimes returns a bar with no price or volume (a trading halt, a
    # bad tick). int(NaN) would fail the whole task for every ticker, so drop
    # such bars and say so.
    incomplete = history[history[["Close", "Adj Close", "Volume"]].isna().any(axis=1)]
    if len(incomplete):
        logger.warning("%s: dropping %d bar(s) with no price or volume: %s", ticker, len(incomplete),
                       ", ".join(str(d.date()) for d in incomplete.index[:5]))
        history = history.drop(incomplete.index)

    cutoff = _last_complete_trade_date()
    partial = history[history.index.date > cutoff]
    if len(partial):
        logger.info("%s: dropping %d in-progress bar(s) after %s", ticker, len(partial), cutoff)
        history = history[history.index.date <= cutoff]

    source_url = f"yfinance://{ticker}/history?start={start}&interval=1d"
    rows = [
        with_provenance({
            "ticker": ticker.upper(),
            "trade_date": ts.date().isoformat(),
            "open": float(r["Open"]),
            "high": float(r["High"]),
            "low": float(r["Low"]),
            "close": float(r["Close"]),
            "adj_close": float(r["Adj Close"]),
            "volume": int(r["Volume"]),
        }, source_url=source_url)
        for ts, r in history.iterrows()
    ]

    logger.info("%s: %d daily prices %s to %s", ticker, len(rows), rows[0]["trade_date"], rows[-1]["trade_date"])
    return rows
