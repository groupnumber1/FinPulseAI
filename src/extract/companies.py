"""The company universe: one row per company in dbt/seeds/company_reference.csv.

That file is the single place a company is defined. dbt loads it as a seed
(names and sectors for dim_company); the DAG, the agent tools, the news search
and the apps read it through this module. Adding a company is one row there,
then one DAG run for that ticker (README: "Adding a company").

Only ticker, display_name and sector are required. The news_* columns are for
names that need help in a news search; empty means the default below:
  news_query        first search, "<news_query> news"      default: display_name
  news_quoted_name  backup searches use it in quotes      default: display_name
  headline_names    "|"-separated names a headline must contain (matched with
                    capitals)                              default: display_name
  news_exclude      regex: headlines that name the company but aren't about it
The ticker also counts as a headline name when it has 3+ letters (AAPL, COST);
1-2 letter tickers (V, W, BA) are ordinary words or initials.
"""
import csv
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

REGISTRY = Path(__file__).resolve().parents[2] / "dbt" / "seeds" / "company_reference.csv"
_TICKER = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


@dataclass(frozen=True)
class Company:
    ticker: str
    display_name: str
    sector: str
    news_query: str
    news_quoted_name: str
    headline_names: tuple[str, ...]
    news_exclude: str | None


def _company(row: dict) -> Company:
    ticker = (row.get("ticker") or "").strip().upper()
    name = (row.get("display_name") or "").strip()
    sector = (row.get("sector") or "").strip()
    if not _TICKER.match(ticker) or not name or not sector:
        raise ValueError(f"{REGISTRY.name}: bad row {row!r} (needs a ticker, a display_name and a sector)")
    # A blank or "|"-only cell falls back to the name too; an empty list would
    # make the headline check match every headline.
    names = [n.strip() for n in (row.get("headline_names") or "").split("|") if n.strip()] or [name]
    if len(ticker) >= 3:
        names.append(ticker)
    exclude = (row.get("news_exclude") or "").strip() or None
    if exclude:
        try:
            re.compile(exclude)   # fail on load, not in the middle of a DAG run
        except re.error as e:
            raise ValueError(f"{REGISTRY.name}: {ticker} news_exclude is not a valid pattern: {e}") from e
    return Company(
        ticker=ticker,
        display_name=name,
        sector=sector,
        news_query=(row.get("news_query") or "").strip() or name,
        news_quoted_name=(row.get("news_quoted_name") or "").strip() or name,
        headline_names=tuple(dict.fromkeys(names)),
        news_exclude=exclude,
    )


@lru_cache(maxsize=1)
def companies() -> dict[str, Company]:
    with REGISTRY.open(newline="") as f:
        rows = [_company(r) for r in csv.DictReader(f)]
    found = {}
    for c in rows:
        if c.ticker in found:
            raise ValueError(f"{REGISTRY.name}: {c.ticker} is listed twice")
        found[c.ticker] = c
    if not found:
        raise ValueError(f"{REGISTRY.name} lists no companies")
    return found


def tickers() -> list[str]:
    return list(companies())


def get(ticker: str) -> Company:
    return companies()[ticker.upper()]
