"""Usage log: one row per question in FINPULSEAI.APP.USAGE_LOG
(src/load/create_usage_log.sql), from the chat app and the API.

Best effort: the row is written in a background thread, and a failed write is
only logged, so logging never slows down or breaks an answer. Written with the
verdict-store role, which can add rows to this table and read nothing else of
it. Off when SNOWFLAKE_VERDICT_ROLE is unset or USAGE_LOG=off. dbt summarizes
the rows per day in fct_usage_daily.
"""
import logging
import os
import threading
import uuid
from datetime import datetime, timezone

logger = logging.getLogger(__name__)
TABLE = "FINPULSEAI.APP.USAGE_LOG"
MAX_QUESTION_CHARS = 500


def enabled() -> bool:
    return bool(os.getenv("SNOWFLAKE_VERDICT_ROLE")) and os.getenv("USAGE_LOG", "").lower() != "off"


def row(source: str, username: str, question: str, answer=None, latency_s: float = 0.0,
        error: str | None = None, now: datetime | None = None) -> dict:
    """The row for one question. `answer` is an agents.chat.Answer, or None
    when answering failed (then `error` names the exception type)."""
    tools = list(dict.fromkeys(t["name"] for t in answer.tool_calls)) if answer else []
    return {
        "event_id": uuid.uuid4().hex,
        "created_at": (now or datetime.now(timezone.utc)).isoformat(),
        "source": source,
        "username": username or "guest",
        "question": (question or "")[:MAX_QUESTION_CHARS],
        "tools": ",".join(tools) or None,
        "verdict_tickers": (",".join(v.ticker for v in answer.verdicts) or None) if answer else None,
        "llm_calls": len(answer.calls) if answer else 0,
        "cost_usd": round(answer.cost_usd, 6) if answer else 0.0,
        "latency_s": round(latency_s, 2),
        "check_passed": bool(answer) and not answer.unverified,
        "rewritten": bool(answer and answer.rewritten),
        "error": error,
    }


def _write(r: dict) -> None:
    from agents import verdict_store

    cols = ", ".join(r)
    try:
        verdict_store._execute(f"insert into {TABLE} ({cols}) values ({', '.join(f'%({c})s' for c in r)})", r)
    except Exception as e:          # never let logging break an answer
        logger.warning("usage log write failed: %s", type(e).__name__)


def record(source: str, username: str, question: str, answer=None, latency_s: float = 0.0,
           error: str | None = None, background: bool = True) -> dict | None:
    """Log one question. Returns the row (None when the log is off)."""
    if not enabled():
        return None
    r = row(source, username, question, answer, latency_s, error)
    if background:
        threading.Thread(target=_write, args=(r,), daemon=True).start()
    else:
        _write(r)
    return r
