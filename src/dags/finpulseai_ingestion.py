"""FinPulseAI ingestion DAG.

Flow:
    extract_sec (filings + XBRL + risk factors) ─┐
                                                  ├─> validate_and_cross_check ─> load_to_snowflake (MERGE) ─> run_dbt (rebuild star schema) ─> check_golden_facts ─> refresh_verdicts
    extract_market (yfinance) ────────────────────┤
    extract_news (Tavily) ────────────────────────┘

The two extract branches run in parallel and write CSVs to
data/raw/<run_id>/<TICKER>/ (see extract/storage.py); only file paths go
through XCom.

Run for a subset of companies with the `tickers` param, e.g. trigger with
config {"tickers": ["AAPL"]}. Default is the full company universe.

Schedule: PIPELINE_SCHEDULE in .env, a cron expression in UTC. Unset (the
default, for laptops) means manual runs only, so unpausing the DAG never starts
a 12-company run. The server sets "30 22 * * 1-5": weekdays at 22:30 UTC (5:30
pm New York in winter), after the close and the 4:30 pm partial-bar cutoff in
extract/market_data.py. News costs 1-3 Tavily credits per company per run.

TODO:
- Consider dynamic task mapping (.expand) over tickers for per-ticker parallelism
  (cap SEC concurrency - see extract/http_client.py).
"""
import logging
import os
from datetime import datetime, timedelta

from airflow.sdk import Param, dag, get_current_context, task

from extract.config import PRICE_LOOKBACK_DAYS, TICKERS

logger = logging.getLogger(__name__)


def _run_tickers() -> tuple[list[str], str]:
    """Tickers requested for this run (validated against the universe) + the run id."""
    context = get_current_context()
    tickers = [t.upper() for t in context["params"]["tickers"]]
    unknown = sorted(set(tickers) - set(TICKERS))
    if unknown:
        raise ValueError(f"Not in the company universe: {unknown}. Allowed: {TICKERS}")
    return tickers, context["run_id"]


def _finish(results: dict, errors: dict, what: str) -> dict:
    """Log a per-ticker summary; fail the task if any ticker failed (files for
    the others are already written)."""
    for ticker, info in results.items():
        logger.info("%s %s: %s", what, ticker, {k: v["rows"] for k, v in info.items()})
    if errors:
        raise RuntimeError(f"{what} failed for {len(errors)} ticker(s): {errors}")
    return results


@dag(
    dag_id="finpulseai_ingestion",
    schedule=os.getenv("PIPELINE_SCHEDULE") or None,
    start_date=datetime(2026, 1, 1),
    catchup=False,
    # One run at a time: two runs would download twice, MERGE into the same
    # RAW tables at once and could both remake (and pay for) the same cards.
    # A run started while another is going waits in the queue.
    max_active_runs=1,
    # Every task is safe to re-run (extracts rewrite their CSVs, the load is a
    # MERGE, dbt rebuilds), so retry transient failures - e.g. the task runner
    # timing out on its first call to the API server after the stack sat idle.
    default_args={"retries": 2, "retry_delay": timedelta(minutes=1)},
    tags=["finpulseai", "ingestion"],
    params={
        "tickers": Param(
            TICKERS,
            type="array",
            description="Tickers to ingest. Use one (e.g. [\"AAPL\"]) to test.",
        ),
    },
)
def finpulseai_ingestion():

    @task
    def extract_sec() -> dict:
        """Filings + XBRL facts + risk factors (Item 1A, 10-Ks only) per ticker -> CSV,
        plus the risk text split into embedded passages for retrieval."""
        from extract import risk_passages, sec_edgar, storage

        tickers, run_id = _run_tickers()
        folder = storage.run_dir(run_id)
        results, errors = {}, {}
        for ticker in tickers:
            try:
                filings = sec_edgar.extract_filings(ticker)
                facts = sec_edgar.extract_xbrl_facts(ticker)
                risk_factors = sec_edgar.extract_risk_factors(ticker, filings=filings)
                passages = risk_passages.build_passage_rows(risk_factors)
                results[ticker] = {
                    "sec_filings": {"path": storage.write_rows(filings, folder, ticker, "sec_filings"), "rows": len(filings)},
                    "xbrl_facts": {"path": storage.write_rows(facts, folder, ticker, "xbrl_facts"), "rows": len(facts)},
                    "risk_factors": {"path": storage.write_rows(risk_factors, folder, ticker, "risk_factors"), "rows": len(risk_factors)},
                    "risk_passages": {"path": storage.write_rows(passages, folder, ticker, "risk_passages"), "rows": len(passages)},
                }
            except Exception as e:
                logger.exception("SEC extraction failed for %s", ticker)
                errors[ticker] = f"{type(e).__name__}: {e}"
        return _finish(results, errors, "SEC")

    @task
    def extract_market() -> dict:
        """Daily price/volume per ticker -> CSV."""
        from extract import market_data, storage

        tickers, run_id = _run_tickers()
        folder = storage.run_dir(run_id)
        results, errors = {}, {}
        for ticker in tickers:
            try:
                prices = market_data.extract_prices(ticker, PRICE_LOOKBACK_DAYS)
                results[ticker] = {
                    "market_prices": {"path": storage.write_rows(prices, folder, ticker, "market_prices"), "rows": len(prices)},
                }
            except Exception as e:
                logger.exception("Market extraction failed for %s", ticker)
                errors[ticker] = f"{type(e).__name__}: {e}"
        return _finish(results, errors, "Market")

    @task
    def extract_news() -> dict:
        """Recent news per ticker (Tavily, one credit each) -> CSV.

        Unlike the other extracts, news never blocks the run: no key means news
        is switched off, and a ticker whose search fails is logged and skipped.
        It only fails if every ticker failed, which means the key or the plan
        is the problem, not one search."""
        import os

        from extract import news, storage

        tickers, run_id = _run_tickers()
        if not os.getenv("TAVILY_API_KEY"):
            logger.warning("TAVILY_API_KEY not set: skipping news")
            return {}
        folder = storage.run_dir(run_id)
        results, errors = {}, {}
        for ticker in tickers:
            try:
                rows = news.extract_news(ticker)
                results[ticker] = {"news": {"path": storage.write_rows(rows, folder, ticker, "news"), "rows": len(rows)}}
            except Exception as e:
                logger.exception("News extraction failed for %s", ticker)
                errors[ticker] = f"{type(e).__name__}: {e}"
        if errors and not results:
            raise RuntimeError(f"News failed for every ticker: {errors}")
        if errors:
            logger.warning("News skipped for %d ticker(s): %s", len(errors), str(errors))
        return results

    @task
    def validate_and_cross_check(sec: dict, market: dict, news: dict) -> dict:
        """Schema/coverage checks per ticker + cross_check; fails on a hard error,
        logs warnings (e.g. a filing with no XBRL facts yet) and passes through."""
        from validate import validation

        tickers, _ = _run_tickers()
        validated, errors, warnings = {}, {}, {}
        for ticker in tickers:
            try:
                filings = validation.validate_filings(sec[ticker]["sec_filings"]["path"], ticker)
                xbrl = validation.validate_xbrl(sec[ticker]["xbrl_facts"]["path"], ticker)
                prices = validation.validate_prices(market[ticker]["market_prices"]["path"], ticker)
                validation.validate_risk_factors(sec[ticker]["risk_factors"]["path"], ticker)
                validation.validate_risk_passages(sec[ticker]["risk_passages"]["path"], ticker)
                news_path = news.get(ticker, {}).get("news", {}).get("path")
                validation.validate_news(news_path, ticker)
                warnings[ticker] = validation.cross_check(ticker, filings, xbrl, prices)
                validated[ticker] = {
                    "sec_filings": sec[ticker]["sec_filings"]["path"],
                    "xbrl_facts": sec[ticker]["xbrl_facts"]["path"],
                    "market_prices": market[ticker]["market_prices"]["path"],
                    "risk_factors": sec[ticker]["risk_factors"]["path"],
                    "risk_passages": sec[ticker]["risk_passages"]["path"],
                    "news": news_path,
                }
            except validation.ValidationError as e:
                logger.exception("Validation failed for %s", ticker)
                errors[ticker] = str(e)
        if errors:
            raise RuntimeError(f"Validation failed for {len(errors)} ticker(s): {errors}")
        if any(warnings.values()):
            # Never pass a bare dict as the sole logging arg: Python's logging treats a lone
            # Mapping argument as %(key)s-style named substitution, not a %s positional value,
            # which breaks a plain "%s" format string. str(...) sidesteps that special case.
            logger.warning("Validation warnings: %s", str({t: w for t, w in warnings.items() if w}))
        return validated

    @task
    def load_to_snowflake(validated: dict) -> dict:
        """MERGE each ticker's validated CSVs into RAW_SEC_FILINGS, RAW_XBRL_FACTS,
        RAW_MARKET_PRICES, RAW_RISK_FACTORS, RAW_RISK_PASSAGES, RAW_NEWS. One
        connection for the whole task."""
        import pandas as pd

        from load import snowflake_loader as sf

        table_for = {
            "sec_filings": "RAW_SEC_FILINGS",
            "xbrl_facts": "RAW_XBRL_FACTS",
            "market_prices": "RAW_MARKET_PRICES",
            "risk_factors": "RAW_RISK_FACTORS",
            "risk_passages": "RAW_RISK_PASSAGES",
            "news": "RAW_NEWS",
        }
        def _read_records(path: str | None) -> list[dict]:
            # risk_factors.csv can be legitimately empty (no 10-K matched the
            # Item 1A heading patterns) - pandas errors on a columnless empty
            # file, so treat that as zero rows rather than a failure. No path:
            # news was switched off or its search failed for this ticker.
            if not path:
                return []
            try:
                return pd.read_csv(path).to_dict("records")
            except pd.errors.EmptyDataError:
                return []

        conn = sf.get_connection()
        try:
            merged = {}
            for ticker, paths in validated.items():
                records = {dataset: _read_records(paths[dataset]) for dataset in table_for}
                # A 10-K's passages are replaced as a group, not upserted:
                # re-splitting its text can change how many passages there are.
                sf.delete_where_in(conn, "RAW_RISK_PASSAGES", "accession_no",
                                   sorted({r["accession_no"] for r in records["risk_passages"]}))
                merged[ticker] = {
                    dataset: sf.merge_rows(conn, table, records[dataset])
                    for dataset, table in table_for.items()
                }
                logger.info("%s: loaded %s", ticker, merged[ticker])
            return merged
        finally:
            conn.close()

    @task
    def run_dbt(loaded: dict) -> str:
        """Rebuild the star schema on top of what load_to_snowflake just
        merged into RAW. `dbt build` runs models in dependency order and
        their tests together, failing the task if either does.

        `loaded` isn't used for anything but making this task depend on
        load_to_snowflake finishing first.
        """
        import os
        import subprocess

        project_dir = os.environ["DBT_PROJECT_DIR"]
        profiles_dir = os.environ.get("DBT_PROFILES_DIR", project_dir)
        # dev = the personal ANALYTICS_<NAME>_* schemas from .env; prod = the
        # shared ANALYTICS_* schemas, only for a deployment built from main.
        target = os.environ.get("DBT_TARGET", "dev")

        for cmd in (["dbt", "deps"], ["dbt", "build", "--target", target]):
            result = subprocess.run(
                [*cmd, "--project-dir", project_dir, "--profiles-dir", profiles_dir],
                capture_output=True, text=True,
            )
            logger.info(result.stdout)
            if result.returncode != 0:
                logger.error(result.stderr)
                raise RuntimeError(f"`{' '.join(cmd)}` failed (exit {result.returncode})")
        return "dbt build succeeded"

    @task(retries=0)   # a mismatch won't fix itself on a retry
    def check_golden_facts(built: str) -> dict:
        """Check the warehouse against figures copied by hand from the SEC
        filings (evals/golden_facts.csv). Fails the run if any figure drifted:
        a data, mapping or model bug, caught before the agents read it. No LLM
        calls, a few small queries."""
        import sys

        sys.path.insert(0, os.environ.get("EVALS_DIR", "/opt/airflow/evals"))
        from run_golden_facts import warehouse_check

        tickers, _ = _run_tickers()
        failures, missing = warehouse_check(tickers)
        for m in missing:
            logger.warning("golden fact not checked: %s", m)
        if failures:
            raise RuntimeError(f"{len(failures)} golden fact(s) no longer match the SEC: {failures}")
        logger.info("golden facts: all checked figures match (%d not in the window)", len(missing))
        return {"failures": 0, "missing": len(missing)}

    @task(retries=0)   # a retry could pay for the same cards twice
    def refresh_verdicts(checked: dict) -> dict:
        """Remake the verdict card of every company whose latest filing is
        newer than its saved card (src/agents/refresh.py). Nothing to do, and
        no cost, on days without a new 10-Q or 10-K; capped per run by
        VERDICT_REFRESH_BUDGET_USD. Runs only after the golden facts passed,
        so a card is never built on data that failed the check."""
        from agents.refresh import refresh

        tickers, _ = _run_tickers()
        return refresh(tickers)

    sec = extract_sec()
    market = extract_market()
    news = extract_news()
    refresh_verdicts(check_golden_facts(run_dbt(load_to_snowflake(validate_and_cross_check(sec, market, news)))))


finpulseai_ingestion()
