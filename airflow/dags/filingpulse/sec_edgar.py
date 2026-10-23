"""SEC EDGAR extraction helpers.

TODO:
- Map ticker -> CIK via https://www.sec.gov/files/company_tickers.json
- Pull filing metadata from https://data.sec.gov/submissions/CIK##########.json
- Pull XBRL facts from https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json
- Pull the Risk Factors section (Item 1A) text for 10-Ks so dbt can compute
  the risk-language delta between consecutive filings.
- Make EVERY request through http_client.sec_get_json / sec_get_text - it sends
  SEC_EDGAR_USER_AGENT and handles throttling (< 10 req/sec) + retries.
- Item 1A extraction: start with BeautifulSoup + regex (cut from the "Item 1A"
  heading to "Item 1B"/"Item 2"; skip the table-of-contents match). Only consider
  Docling if that fails on too many filings.
- Wrap each risk-factor row with provenance.with_provenance(row, url, risk_text)
  so content_hash can be used to skip unchanged text.
"""
from filingpulse.http_client import sec_get_json, sec_get_text  # noqa: F401
from filingpulse.provenance import with_provenance  # noqa: F401


def get_cik_map() -> dict[str, str]:
    """TODO: return {ticker: zero-padded 10-digit CIK}."""
    raise NotImplementedError


def extract_filings(ticker: str) -> list[dict]:
    """TODO: return filing metadata rows (accession_no, form, filed_date, period, url, ...)."""
    raise NotImplementedError


def extract_xbrl_facts(ticker: str) -> list[dict]:
    """TODO: flatten companyfacts JSON into rows
    (ticker, cik, taxonomy, concept, unit, value, period_end, fiscal_year, fiscal_period, form, accession_no).
    """
    raise NotImplementedError


def extract_risk_factors(ticker: str, accession_no: str) -> str:
    """TODO: download the filing document and extract Item 1A text."""
    raise NotImplementedError
