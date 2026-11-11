"""SEC EDGAR extraction.

Endpoints (all through http_client so every request carries
SEC_EDGAR_USER_AGENT and stays under SEC's 10 req/sec limit):
- https://www.sec.gov/files/company_tickers.json            ticker -> CIK (JSON)
- https://data.sec.gov/submissions/CIK##########.json         filing history (JSON)
- https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json   XBRL facts (JSON)
- each filing's primary_doc_url (from extract_filings)        Item 1A text (HTML)
"""
import logging
import re
from datetime import date, timedelta

from bs4 import BeautifulSoup

from extract.config import FILING_FORMS, LOOKBACK_YEARS, XBRL_CONCEPTS
from extract.http_client import sec_get_json, sec_get_text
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


def _flex(word: str) -> str:
    """Regex for `word` tolerant of stray whitespace between its letters.

    SEC HTML sometimes splits a single word across adjacent inline tags
    (e.g. a style change mid-word); get_text() then inserts a separator
    right in the middle of it, turning "RISK" into "RIS\\nK". \\s* between
    every letter absorbs that without over-matching normal text.
    """
    return r"\s*".join(re.escape(ch) for ch in word)


# Headings vary in punctuation between "Item 1A" and "Risk Factors" - a
# period, a colon, a hyphen, or an en/em dash - so the separator is a
# character class rather than a fixed string.
_SEP = r"\s*[.:\-–—]*\s*"
_RISK_FACTORS_START_RE = re.compile(
    rf"item{_SEP}1\s*a{_SEP}{_flex('risk')}\s*{_flex('factors')}", re.IGNORECASE
)
_RISK_FACTORS_END_RE = re.compile(
    rf"item{_SEP}1\s*b{_SEP}{_flex('unresolved')}\s*{_flex('staff')}\s*{_flex('comments')}"
    rf"|item{_SEP}2{_SEP}{_flex('properties')}"
    # Item 1C (Cybersecurity, 10-Ks since FY2023) ends the section for a filer
    # that omits the Item 1B heading. Only as a heading at the start of a line:
    # risk factors cite it mid-sentence ("See Part I, Item 1C, Cybersecurity,
    # in this Annual Report"; Wayfair's 10-Ks do), and ending there would cut
    # the section to a third.
    rf"|(?m:^[ \t]*)item{_SEP}1\s*c{_SEP}{_flex('cybersecurity')}",
    re.IGNORECASE,
)
# A real Item 1A section runs for pages; a table-of-contents match is just a
# heading immediately followed by the next heading. Below this, treat it as
# a false positive rather than real text.
MIN_RISK_TEXT_CHARS = 500


# Elements that start a new line in the rendered document. Everything else
# (links, spans, inline-XBRL number tags) flows inline.
_BLOCK_TAGS = ("p", "div", "tr", "li", "table", "section", "h1", "h2", "h3", "h4", "h5", "h6")
_CELL_TAGS = ("td", "th")


def _html_to_text(html: str) -> str:
    """HTML -> text, with a line break only where the document has one.

    get_text("\n") put a break at EVERY tag. That split sentences at each
    hyperlink or tagged number ('see "Note 20" in Item 8' became four lines)
    and even split words at style changes ("RIS\nK FACTORS")."""
    soup = BeautifulSoup(html, "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for cell in soup.find_all(_CELL_TAGS):
        cell.append(" ")
    for block in soup.find_all(_BLOCK_TAGS):
        block.append("\n")
    return soup.get_text()


def _extract_item_1a(html: str) -> str | None:
    """Pull the Item 1A "Risk Factors" section out of a 10-K's primary document.

    The heading "Item 1A" appears at least twice: once in the table of
    contents (immediately followed by the next heading, since there's no
    body text between TOC entries) and once for the real section. We pair
    every start heading with the next end heading after it and keep the
    pair with the most text between them - the real section has far more
    content between its headings than a TOC entry does.

    Known gap: some filers (e.g. Intel's recent 10-Ks) never put "Item 1A."
    directly before the body heading at all - only a repeating page-header
    string ("Risk Factors and Other Key Information") marks the section, and
    the only "Item 1A" text in the whole document is in an index at the very
    end. That's a different enough document structure that it isn't worth a
    bespoke parser for one filer; returns None and the pipeline logs a
    warning and moves on (same policy as a missing XBRL concept).
    """
    text = _html_to_text(html)

    starts = [m.start() for m in _RISK_FACTORS_START_RE.finditer(text)]
    ends = [m.start() for m in _RISK_FACTORS_END_RE.finditer(text)]
    if not starts or not ends:
        return None

    best_span = None
    for s in starts:
        e = next((e for e in ends if e > s), None)
        if e is not None and (best_span is None or (e - s) > (best_span[1] - best_span[0])):
            best_span = (s, e)
    if best_span is None:
        return None

    section = re.sub(r"\n{3,}", "\n\n", text[best_span[0]:best_span[1]].strip())
    return section if len(section) >= MIN_RISK_TEXT_CHARS else None


def extract_risk_factors(ticker: str, filings: list[dict] | None = None) -> list[dict]:
    """Item 1A "Risk Factors" text for every 10-K in the lookback window.

    Only 10-Ks, not 10-Qs: a 10-Q only has to disclose *material changes* to
    risk factors (often just "No material changes"), so there's no full
    section to extract most quarters.

    Pass the already-fetched `filings` (from extract_filings) to avoid
    re-hitting the submissions endpoint; otherwise it's fetched here.
    """
    if filings is None:
        filings = extract_filings(ticker)

    annual_filings = [f for f in filings if f["form"] == "10-K"]
    rows = []
    for f in annual_filings:
        url = f["primary_doc_url"]
        try:
            risk_text = _extract_item_1a(sec_get_text(url))
        except Exception:
            logger.exception("%s: failed to fetch/parse risk factors for %s", ticker, f["accession_no"])
            continue
        if risk_text is None:
            logger.warning("%s: could not locate Item 1A in %s (%s)", ticker, f["accession_no"], url)
            continue
        rows.append(with_provenance({
            "accession_no": f["accession_no"],
            "ticker": ticker.upper(),
            "filed_date": f["filed_date"],
            "risk_text": risk_text,
        }, source_url=url, content=risk_text))

    logger.info("%s: risk factors extracted for %d/%d 10-K filing(s)",
                ticker, len(rows), len(annual_filings))
    return rows
