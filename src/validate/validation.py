"""Validation + cross-checks between SEC and market data.

Implemented:
- Schema checks: required columns present, no null keys.
- Coverage: every requested ticker produced rows for every dataset.
- Freshness: latest price date is a recent trading day; latest filing isn't
  stale (warns rather than fails - see the Visa case in the README, where a
  real filing can lag SEC's own XBRL data by weeks).

TODO (needs data the extractors don't pull yet):
- shares outstanding (XBRL dei:EntityCommonStockSharesOutstanding) vs. yfinance
  sharesOutstanding within a tolerance (requires yf.Ticker(t).info)
- filing dates fall on/near trading days present in the price data
- implied market cap (price * XBRL shares) within tolerance of yfinance market cap

Policy: missing/malformed required columns and empty datasets are hard errors
(raise). Everything else (staleness, missing optional concepts) is a warning,
logged and returned in the report so load_to_snowflake can proceed.
"""
import logging
from datetime import date, timedelta

import pandas as pd

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = {
    "sec_filings": ["accession_no", "ticker", "form", "filed_date"],
    "xbrl_facts": ["cik", "ticker", "concept", "value", "period_end", "accession_no"],
    "market_prices": ["ticker", "trade_date", "close", "volume"],
}
KEY_COLUMNS = {
    "sec_filings": ["accession_no"],
    "xbrl_facts": ["accession_no", "concept"],
    "market_prices": ["ticker", "trade_date"],
}

# How stale data can be before we warn. Filings lag their period by quarters,
# so this just catches "the extractor silently returned last year's data".
MAX_FILING_AGE_DAYS = 400
MAX_PRICE_AGE_DAYS = 7


class ValidationError(RuntimeError):
    """Raised on a hard failure (missing columns, null keys, empty dataset)."""


def _check_schema(df: pd.DataFrame, dataset: str, ticker: str) -> None:
    if df.empty:
        raise ValidationError(f"{ticker}/{dataset}: no rows")
    missing_cols = set(REQUIRED_COLUMNS[dataset]) - set(df.columns)
    if missing_cols:
        raise ValidationError(f"{ticker}/{dataset}: missing required column(s) {missing_cols}")
    null_keys = df[KEY_COLUMNS[dataset]].isna().any(axis=1).sum()
    if null_keys:
        raise ValidationError(f"{ticker}/{dataset}: {null_keys} row(s) with a null key column")


def validate_filings(path: str, ticker: str) -> pd.DataFrame:
    """Load + schema-check a sec_filings.csv. Returns the validated DataFrame."""
    df = pd.read_csv(path)
    _check_schema(df, "sec_filings", ticker)
    latest = df["filed_date"].max()
    if (date.today() - date.fromisoformat(latest)).days > MAX_FILING_AGE_DAYS:
        logger.warning("%s: latest filing is from %s (> %d days old)", ticker, latest, MAX_FILING_AGE_DAYS)
    return df


def validate_prices(path: str, ticker: str) -> pd.DataFrame:
    """Load + schema-check a market_prices.csv. Returns the validated DataFrame."""
    df = pd.read_csv(path)
    _check_schema(df, "market_prices", ticker)
    latest = df["trade_date"].max()
    if (date.today() - date.fromisoformat(latest)).days > MAX_PRICE_AGE_DAYS:
        logger.warning("%s: latest price is from %s (> %d days old)", ticker, latest, MAX_PRICE_AGE_DAYS)
    return df


def validate_xbrl(path: str, ticker: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    _check_schema(df, "xbrl_facts", ticker)
    return df


def cross_check(ticker: str, filings: pd.DataFrame, xbrl: pd.DataFrame, prices: pd.DataFrame) -> list[str]:
    """Cross-dataset checks that don't need extra data (the market-cap /
    shares-outstanding tolerance checks above are TODO). Returns a list of
    warning strings; raises ValidationError only on a hard failure."""
    warnings = []

    filed_accessions = set(filings["accession_no"])
    xbrl_accessions = set(xbrl["accession_no"])
    orphan_filings = sorted(filed_accessions - xbrl_accessions)
    if orphan_filings:
        # Expected occasionally - e.g. SEC's companyfacts lagging a just-filed
        # 10-Q (see the Visa case in the README). A warning, not a failure.
        warnings.append(f"{ticker}: {len(orphan_filings)} filing(s) with no XBRL facts yet: {orphan_filings}")

    first_filed = filings["filed_date"].min()
    price_dates = set(prices["trade_date"])
    if not any(d >= first_filed for d in price_dates):
        raise ValidationError(f"{ticker}: no price data overlaps the filing history (filings from {first_filed})")

    for w in warnings:
        logger.warning(w)
    return warnings
