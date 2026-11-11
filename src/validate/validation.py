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
(raise) for sec_filings/xbrl_facts/market_prices. Risk factors is the
exception - Item 1A extraction can legitimately come back empty for a 10-K
whose layout doesn't match the heading patterns, so an empty result there is
a warning, not a failure (see validate_risk_factors).
"""
import logging
from datetime import date, timedelta

import pandas as pd

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = {
    "sec_filings": ["accession_no", "ticker", "form", "filed_date"],
    "xbrl_facts": ["cik", "ticker", "concept", "value", "period_end", "accession_no"],
    "market_prices": ["ticker", "trade_date", "close", "volume"],
    "risk_factors": ["accession_no", "ticker", "filed_date", "risk_text"],
    "risk_passages": ["accession_no", "passage_no", "ticker", "passage_text", "embedding", "embedding_model"],
    "news": ["ticker", "url", "title", "source", "published_at"],
}
KEY_COLUMNS = {
    "sec_filings": ["accession_no"],
    "xbrl_facts": ["accession_no", "concept"],
    "market_prices": ["ticker", "trade_date"],
    "risk_factors": ["accession_no"],
    "risk_passages": ["accession_no", "passage_no"],
    "news": ["ticker", "url"],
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


def validate_risk_factors(path: str, ticker: str) -> pd.DataFrame:
    """Load + schema-check a risk_factors.csv. Unlike the other datasets,
    empty is a warning here, not a hard failure - see the module docstring."""
    try:
        df = pd.read_csv(path)
    except pd.errors.EmptyDataError:
        df = pd.DataFrame(columns=REQUIRED_COLUMNS["risk_factors"])
    if df.empty:
        logger.warning("%s: no risk factors extracted for any 10-K", ticker)
        return df
    _check_schema(df, "risk_factors", ticker)
    return df


def validate_risk_passages(path: str, ticker: str) -> pd.DataFrame:
    """Load + check a risk_passages.csv. Empty is a warning (no risk text for
    any 10-K), like risk_factors. Every embedding must have the model's
    dimension, and all rows the same model, or similarity search would compare
    vectors from different spaces."""
    import json

    from extract.risk_passages import EMBEDDING_DIM, EMBEDDING_MODEL

    try:
        df = pd.read_csv(path)
    except pd.errors.EmptyDataError:
        df = pd.DataFrame(columns=REQUIRED_COLUMNS["risk_passages"])
    if df.empty:
        logger.warning("%s: no risk passages (no Item 1A text for any 10-K)", ticker)
        return df
    _check_schema(df, "risk_passages", ticker)
    if df.duplicated(KEY_COLUMNS["risk_passages"]).any():
        raise ValidationError(f"{ticker}/risk_passages: duplicate (accession_no, passage_no)")
    bad_dims = sum(len(json.loads(e)) != EMBEDDING_DIM for e in df["embedding"])
    if bad_dims:
        raise ValidationError(f"{ticker}/risk_passages: {bad_dims} embedding(s) without {EMBEDDING_DIM} dimensions")
    models = set(df["embedding_model"])
    if models != {EMBEDDING_MODEL}:
        raise ValidationError(f"{ticker}/risk_passages: embedding_model {models}, expected {EMBEDDING_MODEL}")
    return df


def validate_news(path: str | None, ticker: str) -> pd.DataFrame:
    """Load + check a news.csv. Empty (or no file, when news is switched off)
    is a warning, not a failure: news is context for the agents, and a quiet
    week or a Tavily outage shouldn't block loading the filings."""
    try:
        df = pd.read_csv(path) if path else pd.DataFrame(columns=REQUIRED_COLUMNS["news"])
    except pd.errors.EmptyDataError:
        df = pd.DataFrame(columns=REQUIRED_COLUMNS["news"])
    if df.empty:
        logger.warning("%s: no news stories", ticker)
        return df
    _check_schema(df, "news", ticker)
    if set(df["ticker"]) != {ticker}:
        raise ValidationError(f"{ticker}/news: rows for other tickers {set(df['ticker']) - {ticker}}")
    if df.duplicated(KEY_COLUMNS["news"]).any():
        raise ValidationError(f"{ticker}/news: duplicate (ticker, url)")
    if not df["url"].str.startswith("https://").all():
        raise ValidationError(f"{ticker}/news: a url that isn't https")
    if pd.to_datetime(df["published_at"], errors="coerce", utc=True).isna().any():
        raise ValidationError(f"{ticker}/news: an unparseable published_at")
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
