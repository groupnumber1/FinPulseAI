"""Saved verdicts: a repeat "analyze X" returns the stored card for free
instead of paying for the LLM again.

A saved verdict is reused only while all of these are unchanged:
- the company's latest filing with data (a new 10-Q means new figures),
- the prompts (any prompt file's version) and the model,
- the marts schema the evidence came from (dev and prod never mix),
and only for MAX_AGE_DAYS, because the news and prices in the evidence age.

Rows live in FINPULSEAI.APP.AGENT_VERDICTS (src/load/create_verdict_store.sql),
written under SNOWFLAKE_VERDICT_ROLE, a role that can only read and add rows
to that table. The agent tools' read-only role is never given write access.
Without SNOWFLAKE_VERDICT_ROLE, nothing is saved or reused (the pipeline still
runs).
"""
import hashlib
import json
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from agents import prompts
from agents.llm import MODEL
from agents.schemas import Verdict

TABLE = "FINPULSEAI.APP.AGENT_VERDICTS"
MAX_AGE_DAYS = 7
# Only the prompts the verdict pipeline uses: editing the chat prompt must not
# throw away every saved card.
VERDICT_PROMPTS = ("system", "bull", "bear", "judge", "revise")

_lock = threading.Lock()
_conn = None


@dataclass(frozen=True)
class Key:
    ticker: str
    accession_no: str
    marts_schema: str
    model: str
    prompt_hash: str


def prompt_hash() -> str:
    versions = json.dumps({name: prompts.load(name)[1] for name in VERDICT_PROMPTS}, sort_keys=True)
    return hashlib.sha256(versions.encode()).hexdigest()[:16]


def key_for(ticker: str) -> Key:
    """The cache key for a ticker as of now: reads its latest filing from the
    warehouse (one small query, no LLM)."""
    from tools import warehouse

    snapshot = warehouse.get_company_snapshot(ticker)
    return Key(snapshot["ticker"], snapshot["accession_no"], warehouse._marts_schema(),
               MODEL, prompt_hash())


def enabled() -> bool:
    return bool(os.getenv("SNOWFLAKE_VERDICT_ROLE"))


def _connection():
    global _conn
    with _lock:
        if _conn is None or _conn.is_closed():
            from load.snowflake_loader import get_connection

            conn = get_connection(role=os.environ["SNOWFLAKE_VERDICT_ROLE"])
            try:
                conn.cursor().execute("use secondary roles none")  # see create_app_role.sql
            except Exception:
                conn.close()
                raise
            _conn = conn
        return _conn


def _reset_connection() -> None:
    global _conn
    with _lock:
        if _conn is not None:
            try:
                _conn.close()
            except Exception:
                pass
        _conn = None


def _run(sql: str, params: dict, fetch: bool):
    """Run one statement. A connection left idle for hours (the app) gets
    "session expired" from Snowflake: log in again and retry once, as the
    warehouse tools do."""
    from tools.warehouse import _SESSION_EXPIRED

    for attempt in (1, 2):
        cur = _connection().cursor()
        try:
            cur.execute(sql, params)
            return cur.fetchall() if fetch else None
        except Exception as e:
            if attempt == 1 and getattr(e, "errno", None) in _SESSION_EXPIRED:
                _reset_connection()
                continue
            raise
        finally:
            cur.close()


def _fetch(sql: str, params: dict) -> list[tuple]:
    return _run(sql, params, fetch=True)


def _execute(sql: str, params: dict) -> None:
    _run(sql, params, fetch=False)


def _params(key: Key) -> dict:
    return {"ticker": key.ticker, "accession_no": key.accession_no, "marts_schema": key.marts_schema,
            "model": key.model, "prompt_hash": key.prompt_hash}


def find(key: Key, max_age_days: int = MAX_AGE_DAYS, now: datetime | None = None) -> dict | None:
    """The newest saved run record matching `key` and younger than
    `max_age_days`, or None."""
    since = (now or datetime.now(timezone.utc)) - timedelta(days=max_age_days)
    rows = _fetch(
        f"select run from {TABLE} where ticker = %(ticker)s and accession_no = %(accession_no)s "
        "and marts_schema = %(marts_schema)s and model = %(model)s and prompt_hash = %(prompt_hash)s "
        "and created_at >= %(since)s order by created_at desc limit 1",
        {**_params(key), "since": since.isoformat()},
    )
    if not rows:
        return None
    run = rows[0][0]
    return json.loads(run) if isinstance(run, str) else run


def save(key: Key, record: dict) -> str:
    """Store one finished run record (agents/runlog.Run.to_dict()) that has a
    verified verdict. Returns its run_id."""
    verdict = record.get("verdict")
    if not verdict or record.get("error"):
        raise ValueError("only runs with a verified verdict are saved")
    if record["ticker"] != key.ticker:
        raise ValueError(f"run is for {record['ticker']}, key is for {key.ticker}")
    started = datetime.fromisoformat(record["started_at"]).astimezone(timezone.utc)
    run_id = f"{key.ticker}_{started:%Y%m%dT%H%M%SZ}"
    # parse_json can't be used in a VALUES list, hence INSERT ... SELECT.
    _execute(
        f"insert into {TABLE} (run_id, ticker, accession_no, marts_schema, model, prompt_hash, "
        "created_at, rating, confidence, cost_usd, run) "
        "select %(run_id)s, %(ticker)s, %(accession_no)s, %(marts_schema)s, %(model)s, %(prompt_hash)s, "
        "%(created_at)s, %(rating)s, %(confidence)s, %(cost_usd)s, parse_json(%(run)s)",
        {**_params(key), "run_id": run_id, "created_at": started.isoformat(),
         "rating": verdict["rating"], "confidence": verdict["confidence"],
         "cost_usd": record["cost_usd"], "run": json.dumps(record, default=str)},
    )
    return run_id


def verdict_of(record: dict) -> Verdict:
    return Verdict.model_validate(record["verdict"])


def history(ticker: str, marts_schema: str | None = None, limit: int = 20) -> list[dict]:
    """Every saved verdict for a ticker, newest first: when it was made, the
    rating and confidence, and the filing it was based on. The rating history
    comes from this, so no other table is needed."""
    from tools import warehouse

    rows = _fetch(
        f"select created_at, rating, confidence, accession_no from {TABLE} "
        "where ticker = %(ticker)s and marts_schema = %(marts_schema)s "
        "order by created_at desc limit %(limit)s",
        {"ticker": ticker.upper(), "marts_schema": marts_schema or warehouse._marts_schema(),
         "limit": int(limit)})
    return [{"created_at": str(r[0]), "rating": r[1], "confidence": r[2], "accession_no": r[3]}
            for r in rows]


def changes(records: list[dict]) -> list[dict]:
    """The history (newest first) reduced to rating changes, oldest first:
    [{"rating": "watch", "since": "2026-11-11"}, {"rating": "healthy", "since": ...}]."""
    out = []
    for r in reversed(records):
        if not out or out[-1]["rating"] != r["rating"]:
            out.append({"rating": r["rating"], "since": r["created_at"][:10]})
    return out


def get_or_run(ticker: str, refresh: bool = False, llm_factory=None) -> tuple[Verdict, float, bool]:
    """(verdict, cost in USD, whether it was a saved one) for one ticker: the
    saved verdict when one is valid, otherwise a new pipeline run (~$0.02,
    capped per run), saved locally and, when the store is enabled, in
    Snowflake. Raises what the pipeline raises (e.g. VerificationFailed)."""
    from agents.graph import stream
    from agents.llm import AnthropicLLM, Spend
    from agents.runlog import Run

    key = key_for(ticker) if enabled() else None
    if key and not refresh and (saved := find(key)):
        return verdict_of(saved), 0.0, True
    spend = Spend()
    run = Run(ticker, spend)
    llm = llm_factory(spend) if llm_factory else AnthropicLLM(spend)
    try:
        for node, update in stream(ticker, llm):
            run.add(node, update)
    except Exception as e:
        run.error = f"{type(e).__name__}: {e}"
        run.save()
        raise
    run.save()
    if key:
        save(key, run.to_dict())
    return run.state["verdict"], run.cost_usd, False
