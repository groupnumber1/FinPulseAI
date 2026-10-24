"""SEC EDGAR extraction.

Endpoints (all JSON, all through http_client so every request carries
SEC_EDGAR_USER_AGENT and stays under SEC's 10 req/sec limit):
- https://www.sec.gov/files/company_tickers.json            ticker -> CIK
- https://data.sec.gov/submissions/CIK##########.json         filing history
- https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json   XBRL facts

TODO (next): extract_risk_factors - download the 10-K primary document and cut
Item 1A with BeautifulSoup + regex (from the "Item 1A" heading to "Item 1B" /
"Item 2", skipping the table-of-contents match). Wrap rows with
provenance.with_provenance(row, url, risk_text). Only consider Docling if that
fails on too many filings.
"""
import logging
from datetime import date, timedelta

from extract.config import FILING_FORMS, LOOKBACK_YEARS, XBRL_CONCEPTS
from extract.http_client import sec_get_json
from extract.provenance import with_provenance

logger = logging.getLogger(__name__)

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
SUBMISSIONS_PAGE_URL = "https://data.sec.gov/submissions/{name}"
COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik_int}/{accession_nodash}/{document}"

_cik_map: dict[str, str] | None = None


def _cutoff_date() -> str:
    return (date.today() - timedelta(days=365 * LOOKBACK_YEARS)).isoformat()


def get_cik_map() -> dict[str, str]:
    """Return {ticker: zero-padded 10-digit CIK} for every SEC-registered ticker."""
    global _cik_map
    if _cik_map is None:
        data = sec_get_json(TICKERS_URL)
        _cik_map = {row["ticker"].upper(): str(row["cik_str"]).zfill(10) for row in data.values()}
    return _cik_map


def get_cik(ticker: str) -> str:
    cik = get_cik_map().get(ticker.upper())
    if cik is None:
        raise ValueError(f"Ticker {ticker} not found in SEC company_tickers.json")
    return cik


def _recent_to_rows(recent: dict) -> list[dict]:
    """Submissions JSON stores filings column-wise; turn it into row dicts."""
    keys = list(recent.keys())
    return [dict(zip(keys, values)) for values in zip(*(recent[k] for k in keys))]


def extract_filings(ticker: str) -> list[dict]:
    """10-K / 10-Q filing metadata for the lookback window."""
    cik = get_cik(ticker)
    url = SUBMISSIONS_URL.format(cik=cik)
    submissions = sec_get_json(url)
    cutoff = _cutoff_date()

    filings = _recent_to_rows(submissions["filings"]["recent"])
    # "recent" holds the latest ~1000 filings. Heavy filers (lots of Form 4s)
    # push older 10-K/10-Qs into extra pages - fetch those that overlap the window.
    for page in submissions["filings"].get("files", []):
        if page["filingTo"] >= cutoff:
            filings += _recent_to_rows(sec_get_json(SUBMISSIONS_PAGE_URL.format(name=page["name"])))

    rows, seen = [], set()
    for f in filings:
        if f["form"] not in FILING_FORMS or f["filingDate"] < cutoff or f["accessionNumber"] in seen:
            continue
        seen.add(f["accessionNumber"])
        rows.append(with_provenance({
            "accession_no": f["accessionNumber"],
            "cik": cik,
            "ticker": ticker.upper(),
            "company_name": submissions.get("name"),
            "form": f["form"],
            "filed_date": f["filingDate"],
            "period_of_report": f.get("reportDate") or None,
            "primary_doc_url": ARCHIVE_URL.format(
                cik_int=int(cik),
                accession_nodash=f["accessionNumber"].replace("-", ""),
                document=f["primaryDocument"],
            ),
        }, source_url=url))

    logger.info("%s: %d filings (%s) since %s", ticker, len(rows), "/".join(FILING_FORMS), cutoff)
    return rows


def extract_xbrl_facts(ticker: str) -> list[dict]:
    """Flatten companyfacts JSON into one row per reported value, for the
    concepts in config.XBRL_CONCEPTS, from 10-K/10-Q filings in the window.

    A filing reports the same concept for several periods (e.g. a 10-Q has both
    the 3-month and the year-to-date revenue, ending on the same date), so the
    natural key is (cik, taxonomy, concept, unit, period_start, period_end, accession_no).
    """
    cik = get_cik(ticker)
    url = COMPANYFACTS_URL.format(cik=cik)
    facts = sec_get_json(url).get("facts", {})
    cutoff = _cutoff_date()

    rows, seen, missing = [], set(), []
    for taxonomy, concepts in XBRL_CONCEPTS.items():
        for concept in concepts:
            node = facts.get(taxonomy, {}).get(concept)
            if node is None:
                missing.append(f"{taxonomy}:{concept}")
                continue
            for unit, values in node["units"].items():
                for v in values:
                    if v.get("form") not in FILING_FORMS or v.get("filed", "") < cutoff:
                        continue
                    key = (taxonomy, concept, unit, v.get("start"), v["end"], v["accn"])
                    if key in seen:
                        continue
                    seen.add(key)
                    rows.append(with_provenance({
                        "cik": cik,
                        "ticker": ticker.upper(),
                        "taxonomy": taxonomy,
                        "concept": concept,
                        "unit": unit,
                        "value": v["val"],
                        "period_start": v.get("start"),   # None for balance-sheet (instant) facts
                        "period_end": v["end"],
                        "fiscal_year": v.get("fy"),
                        "fiscal_period": v.get("fp"),
                        "form": v["form"],
                        "accession_no": v["accn"],
                        "filed_date": v.get("filed"),
                        "frame": v.get("frame"),          # e.g. CY2024Q3I; set on the "canonical" value
                    }, source_url=url))

    # Missing concepts are normal (aliases - a company uses one revenue tag, not all three).
    logger.info("%s: %d XBRL facts; concepts not reported: %s", ticker, len(rows), ", ".join(missing) or "none")
    return rows


def extract_risk_factors(ticker: str, accession_no: str) -> str:
    """TODO: download the filing document and extract Item 1A text (see module docstring)."""
    raise NotImplementedError
