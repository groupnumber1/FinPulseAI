"""Recent news per company from the Tavily search API.

Filings are months old by the time agents read them; news covers what has
happened since (layoffs, recalls, lawsuits, guidance changes). Agents get it
as context, never as checked numbers: figures are verified only against the
filings (see the agent data contract in docs/dimensional_model.md).

One search per ticker per run (`search_depth: basic` = 1 Tavily credit), limited
to an allow-list of news sites. Rows keep the headline, a snippet, the source,
the URL and the publish date, not whole articles. The load MERGEs on
(ticker, url), so a daily re-run adds only new stories.
"""
import logging
import os
import re
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import requests

from extract.provenance import with_provenance

logger = logging.getLogger(__name__)

API_URL = "https://api.tavily.com/search"
TIMEOUT_SECONDS = 30
MAX_RETRIES = 3
RETRY_STATUSES = {429, 500, 502, 503, 504}

# A ticker alone is ambiguous ("V", "W", "TGT"), so search by name, adding a
# word of context where the name is a common word ("target", "carnival").
SEARCH_TERMS = {
    "AAPL": "Apple", "MSFT": "Microsoft", "COST": "Costco", "V": "Visa payments",
    "BA": "Boeing", "DIS": "Disney", "PTON": "Peloton", "CCL": "Carnival cruise line",
    "CVNA": "Carvana", "INTC": "Intel chipmaker", "W": "Wayfair", "TGT": "Target retailer",
}

# A story is kept only if its headline names the company, matched with its
# capitals so "U.S. intel report" isn't Intel. A first test without this rule
# returned roundups and stories about other companies (GM and Toyota for
# Carvana, a cruise-ship crime for Carnival).
HEADLINE_NAMES = {
    "AAPL": r"Apple|AAPL", "MSFT": r"Microsoft|MSFT", "COST": r"Costco|COST",
    "V": r"Visa", "BA": r"Boeing", "DIS": r"Disney|DIS", "PTON": r"Peloton|PTON",
    "CCL": r"Carnival|CCL", "CVNA": r"Carvana|CVNA", "INTC": r"Intel|INTC",
    "W": r"Wayfair", "TGT": r"Target|TGT",
}
# Headlines that name the company but aren't about it.
HEADLINE_EXCLUDE = {
    "V": r"(?i)\bvisas\b|visa (rules|policy|policies|requirements|applications?|holders?|fees?|ban|program)|immigra",
    "TGT": r"(?i)price target|target price",
}
# Quote pages and market roundups: not a story about the company.
NOT_A_STORY = re.compile(
    r"(?i)stock price|latest (stock )?news|quote & history|headlines\b|"
    r"market open|pre-market|the look ahead|roundup|market talk"
)

# Established news outlets only. Tavily restricts results to these, which also
# drops non-articles (a first test returned tavily.com's own "Boeing" page).
NEWS_DOMAINS = [
    "reuters.com", "apnews.com", "bloomberg.com", "cnbc.com", "wsj.com", "ft.com",
    "nytimes.com", "washingtonpost.com", "axios.com", "marketwatch.com",
    "barrons.com", "finance.yahoo.com", "fortune.com", "businessinsider.com",
    "theguardian.com",
]

SEARCH_DAYS = "week"         # Tavily time_range; a daily run overlaps on purpose
RESULTS_REQUESTED = 20       # Tavily returns several outlets' copies of a story...
STORIES_KEPT = 5             # ...so ask for more than we keep, then de-duplicate
MAX_TITLE_CHARS = 300
MAX_SNIPPET_CHARS = 1500
# Two headlines sharing this share of their words are treated as one story
# (Reuters and CNBC both reporting the same layoffs).
SAME_STORY_OVERLAP = 0.5


class NewsRequestError(RuntimeError):
    """Raised when Tavily fails after retries, or rejects the key or plan."""


def _api_key() -> str:
    key = os.getenv("TAVILY_API_KEY", "").strip()
    if not key:
        raise NewsRequestError("TAVILY_API_KEY is not set (see .env.example)")
    return key


def _search(query: str) -> list[dict]:
    body = {
        "query": query,
        "topic": "news",
        "time_range": SEARCH_DAYS,
        "search_depth": "basic",
        "max_results": RESULTS_REQUESTED,
        "include_domains": NEWS_DOMAINS,
    }
    headers = {"Authorization": f"Bearer {_api_key()}"}
    for attempt in range(MAX_RETRIES):
        resp = requests.post(API_URL, json=body, headers=headers, timeout=TIMEOUT_SECONDS)
        if resp.status_code == 200:
            return resp.json().get("results", [])
        if resp.status_code not in RETRY_STATUSES:
            # 401 bad key; 432/433 plan or pay-as-you-go limit reached. Not
            # worth retrying, and the body never contains the key.
            raise NewsRequestError(f"Tavily returned {resp.status_code}: {resp.text[:200]}")
        logger.warning("Tavily %s (attempt %d/%d)", resp.status_code, attempt + 1, MAX_RETRIES)
        time.sleep(2 ** attempt)
    raise NewsRequestError(f"Tavily failed after {MAX_RETRIES} attempts")


def _clean_title(title: str) -> str:
    # Some outlets leave markup in titles ("... a 'New Decade'<!-- --> - Barron's").
    return re.sub(r"\s+", " ", re.sub(r"<!--.*?-->|<[^>]+>", "", title)).strip()


def _is_about(ticker: str, title: str) -> bool:
    if NOT_A_STORY.search(title) or not re.search(rf"\b({HEADLINE_NAMES[ticker]})\b", title):
        return False
    exclude = HEADLINE_EXCLUDE.get(ticker)
    return not (exclude and re.search(exclude, title))


def _headline_words(title: str, ticker: str) -> set[str]:
    # Drop a trailing " - Reuters" / " | CNBC" and the company's own name,
    # which every headline shares.
    title = re.split(r"\s[-|–]\s(?=[^-|–]*$)", title)[0]
    skip = set(SEARCH_TERMS[ticker].lower().split())
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if len(w) > 2 and w not in skip}


def _is_same_story(a: set[str], b: set[str]) -> bool:
    return bool(a and b) and len(a & b) / len(a | b) >= SAME_STORY_OVERLAP


def _published_at(value) -> str | None:
    try:
        return parsedate_to_datetime(value).isoformat() if value else None
    except (TypeError, ValueError):
        return None


def build_news_rows(ticker: str, results: list[dict]) -> list[dict]:
    """Tavily results (best match first) -> at most STORIES_KEPT rows, one per
    story about the company. Results without a URL, title or publish date,
    or whose headline isn't about the company, are dropped."""
    rows, kept_words = [], []
    for r in results:
        url, title = (r.get("url") or "").strip(), _clean_title(r.get("title") or "")
        published_at = _published_at(r.get("published_date"))
        if not (url.startswith("https://") and title and published_at and _is_about(ticker, title)):
            continue
        words = _headline_words(title, ticker)
        if any(_is_same_story(words, seen) for seen in kept_words):
            continue
        kept_words.append(words)
        snippet = (r.get("content") or "").strip()[:MAX_SNIPPET_CHARS]
        rows.append(with_provenance({
            "ticker": ticker,
            "url": url,
            "title": title[:MAX_TITLE_CHARS],
            "snippet": snippet,
            "source": urlparse(url).netloc.removeprefix("www."),
            "published_at": published_at,
            "relevance_score": round(float(r.get("score") or 0), 4),
            "search_query": f"{SEARCH_TERMS[ticker]} news",
        }, source_url=url, content=f"{title}\n{snippet}"))
        if len(rows) == STORIES_KEPT:
            break
    return rows


def extract_news(ticker: str) -> list[dict]:
    """Recent news rows for one ticker (one Tavily credit)."""
    ticker = ticker.upper()
    rows = build_news_rows(ticker, _search(f"{SEARCH_TERMS[ticker]} news"))
    logger.info("%s: %d news stories", ticker, len(rows))
    return rows
