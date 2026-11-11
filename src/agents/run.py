"""Analyze one company from the command line.

    uv run --env-file .env python src/agents/run.py BA --evidence-only   # free: warehouse only
    uv run --env-file .env python src/agents/run.py BA                   # LLM calls (~$0.02-0.03)

Every run with LLM calls is logged to data/runs/<TICKER>_<time>.json: the
verdict, each call's tokens, cost and latency, and the prompt versions.
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents import card, prompts, research  # noqa: E402
from agents.schemas import EvidenceBundle  # noqa: E402
from extract.config import DATA_DIR  # noqa: E402

RUNS_DIR = DATA_DIR / "runs"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ticker")
    ap.add_argument("--evidence-only", action="store_true",
                    help="print the evidence bundle and stop (no LLM calls, no cost)")
    args = ap.parse_args()

    if args.evidence_only:
        bundle = EvidenceBundle(**research.gather(args.ticker))
        print(prompts.render_evidence(bundle))
        print(f"\n{len(bundle.items)} evidence items", file=sys.stderr)
        return 0

    from agents.graph import analyze
    from agents.llm import AnthropicLLM, Spend

    spend = Spend()
    started = time.monotonic()
    verdict, calls = analyze(args.ticker, AnthropicLLM(spend))
    log = {
        "ticker": verdict.ticker,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "latency_s": round(time.monotonic() - started, 2),
        "cost_usd": round(spend.total_usd, 6),
        "prompt_versions": prompts.versions(),
        "calls": calls,
        "verdict": verdict.model_dump(),
    }
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    path = RUNS_DIR / f"{verdict.ticker}_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(log, indent=1, default=str))
    print(card.render(verdict))
    print(f"\n{len(calls)} LLM calls, ${spend.total_usd:.4f}, {log['latency_s']}s. Log: {path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
