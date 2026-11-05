"""One analyst agent: answers a multiple-choice question by calling the
project's warehouse tools (src/tools/warehouse.py), unchanged.

Warehouse results are cached in-process for the run: every agent asks about
the same 12 companies, and the experiment measures the LLM strategies, not
Snowflake. The cache is warmed once at start-up and serves the exact rows the
real tool returns.
"""
import json
import re
import sys
import threading
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
from extract.config import TICKERS  # noqa: E402
from tools import warehouse  # noqa: E402

from llm import MODEL, cost_usd, create_message  # noqa: E402

TEMPERATURE = 1.0   # as in the paper: agents must be able to disagree
# Closed-book answers reason at length (median ~1k output tokens); at 2,000 a
# quarter of them were cut off before the final answer.
MAX_TOKENS = 6000
MAX_TURNS = 8
LETTERS = "ABCDE"

SYSTEM = (
    "You are a financial analyst answering questions about 12 US companies from their "
    "SEC filings, using the FinPulseAI warehouse tools. Always look figures up with the "
    "tools; never answer from memory. Quarters are labelled by each company's own "
    "fiscal calendar, like 'FY2026 Q3'. Reason briefly from the figures, then end your "
    "response with your answer in curly brackets, exactly like {final answer: (A)}."
)

# Closed-book arm: same questions, no warehouse, so agents answer from what
# the model remembers. Errors are common here, which is the regime the paper
# studies.
SYSTEM_NO_TOOLS = (
    "You are a financial analyst answering questions about 12 US companies. You have no "
    "tools or data access: answer from your own knowledge. Quarters are labelled by each "
    "company's own fiscal calendar, like 'FY2026 Q3'. If you are unsure, still choose the "
    "most likely option. Reason briefly, then end your response with your answer in curly "
    "brackets, exactly like {final answer: (A)}."
)
USE_TOOLS = True  # set by run_experiment.py --no-tools

TOOLS = [
    {
        "name": "list_companies",
        "description": warehouse.list_companies.__doc__,
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_company_snapshot",
        "description": warehouse.get_company_snapshot.__doc__,
        "input_schema": {
            "type": "object",
            "properties": {"ticker": {"type": "string", "enum": list(TICKERS)}},
            "required": ["ticker"],
        },
    },
    {
        "name": "get_financial_history",
        "description": warehouse.get_financial_history.__doc__,
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "enum": list(TICKERS)},
                "quarters": {"type": "integer", "minimum": 1, "maximum": warehouse.MAX_QUARTERS,
                             "description": "How many recent quarters (default 8)."},
            },
            "required": ["ticker"],
        },
    },
]

_ANSWER = re.compile(r"\{\s*final answer\s*:\s*\(?\s*([A-E])\s*\)?\s*\}", re.IGNORECASE)
_cache: dict = {}
_lock = threading.Lock()


def warm_cache():
    """Fetch everything the tools can return, once, before agents run in parallel."""
    _cache["list_companies"] = warehouse.list_companies()
    for t in TICKERS:
        _cache[("history", t)] = warehouse.get_financial_history(t, warehouse.MAX_QUARTERS)
        _cache[("snapshot", t)] = warehouse.get_company_snapshot(t)


def _run_tool(name: str, args: dict):
    # Same validation (and error messages) as the real tools.
    if name == "list_companies":
        return _cache["list_companies"]
    ticker = warehouse._ticker(args.get("ticker"))
    if name == "get_company_snapshot":
        return _cache[("snapshot", ticker)]
    if name == "get_financial_history":
        quarters = warehouse._bounded_int("quarters", args.get("quarters", 8), 1, warehouse.MAX_QUARTERS)
        # The real query is "newest first ... limit quarters": a prefix of the 20-row result.
        return _cache[("history", ticker)][:quarters]
    raise warehouse.ToolInputError(f"Unknown tool {name!r}")


def tool_result(block: dict) -> dict:
    try:
        result = _run_tool(block["name"], block.get("input") or {})
        if isinstance(result, list):
            result = {"count": len(result), "rows": result}
        return {"type": "tool_result", "tool_use_id": block["id"],
                "content": json.dumps(result, default=str)}
    except warehouse.ToolInputError as exc:
        return {"type": "tool_result", "tool_use_id": block["id"], "content": str(exc), "is_error": True}


def format_question(q: dict) -> str:
    options = "\n".join(f"({LETTERS[i]}) {opt}" for i, opt in enumerate(q["options"]))
    return f"{q['question']}\n{options}"


def parse_answer(text: str) -> str | None:
    found = _ANSWER.findall(text or "")
    return found[-1].upper() if found else None


def run(prompt: str) -> dict:
    """One agent, one prompt, tool loop until it answers."""
    messages = [{"role": "user", "content": prompt}]
    usage = {"input_tokens": 0, "output_tokens": 0}
    tool_calls, text = 0, ""
    started = time.monotonic()
    for _ in range(MAX_TURNS):
        request = {"system": SYSTEM, "tools": TOOLS} if USE_TOOLS else {"system": SYSTEM_NO_TOOLS}
        resp = create_message(**request, messages=messages, max_tokens=MAX_TOKENS, temperature=TEMPERATURE)
        for k in usage:
            usage[k] += resp["usage"].get(k, 0)
        messages.append({"role": "assistant", "content": resp["content"]})
        text = "\n".join(b["text"] for b in resp["content"] if b["type"] == "text").strip()
        uses = [b for b in resp["content"] if b["type"] == "tool_use"]
        if resp["stop_reason"] != "tool_use" or not uses:
            break
        tool_calls += len(uses)
        messages.append({"role": "user", "content": [tool_result(b) for b in uses]})
    return {
        "answer": parse_answer(text),
        "text": text,
        "tool_calls": tool_calls,
        "latency_s": round(time.monotonic() - started, 2),
        "usage": usage,
        "cost_usd": cost_usd(usage),
    }
