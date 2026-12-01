"""Regenerate verdict cards when a company files something new (the Airflow
DAG runs this after the golden-facts check).

A card is remade only when the company's latest filing with data differs from
the filing behind its newest saved card: a new 10-Q or 10-K, or no card yet.
Days without a new filing cost nothing. A run stops before it would pass
VERDICT_REFRESH_BUDGET_USD (default $0.30, about 12 cards); the rest are
picked up by the next run.

    uv run --env-file .env python src/agents/refresh.py            # all companies
    uv run --env-file .env python src/agents/refresh.py BA DIS     # some
"""
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents import verdict_store  # noqa: E402

logger = logging.getLogger(__name__)
CARD_COST_USD = 0.03          # a little above a typical card (~$0.02), to stay under the cap


def budget_usd() -> float:
    return float(os.getenv("VERDICT_REFRESH_BUDGET_USD") or "0.30")


def refresh(tickers: list[str], budget: float | None = None, run=None) -> dict[str, str]:
    """{ticker: what happened}. `run` defaults to verdict_store.get_or_run."""
    if not verdict_store.enabled():
        return {t: "skipped: no verdict store (SNOWFLAKE_VERDICT_ROLE)" for t in tickers}
    run = run or verdict_store.get_or_run
    budget = budget_usd() if budget is None else budget
    spent, outcome = 0.0, {}
    for ticker in tickers:
        key = verdict_store.key_for(ticker)
        saved = verdict_store.history(ticker, key.marts_schema, limit=1)
        if saved and saved[0]["accession_no"] == key.accession_no:
            outcome[ticker] = "unchanged: no new filing"
            continue
        if spent + CARD_COST_USD > budget:
            outcome[ticker] = f"postponed: run budget ${budget:.2f} reached"
            continue
        try:
            verdict, cost, cached = run(ticker)
        except Exception as e:               # one company's failure doesn't stop the others
            outcome[ticker] = f"failed: {type(e).__name__}"
            logger.warning("%s: verdict refresh failed: %s", ticker, e)
            continue
        spent += cost
        before = saved[0]["rating"] if saved else None
        outcome[ticker] = (f"new card: {verdict.rating}" + (f" (was {before})" if before and before != verdict.rating else "")
                           + f", ${cost:.4f}")
    logger.info("verdict refresh: $%.4f spent: %s", spent, outcome)
    return outcome


if __name__ == "__main__":
    from extract.config import TICKERS

    logging.basicConfig(level=logging.INFO)
    for t, what in refresh([a.upper() for a in sys.argv[1:]] or list(TICKERS)).items():
        print(f"{t:5} {what}")
