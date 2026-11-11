"""Analyze one company from the command line, showing each step as it finishes.

    uv run --env-file .env python src/agents/run.py BA --evidence-only   # free: warehouse only
    uv run --env-file .env python src/agents/run.py BA                   # LLM calls (~$0.01-0.03)

Every run with LLM calls is saved to data/runs/<TICKER>_<time>.json (see
agents/runlog.py) and can be replayed in the Streamlit verdict lab.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents import card, prompts, research  # noqa: E402
from agents.schemas import EvidenceBundle  # noqa: E402


def _cost(calls: list[dict]) -> str:
    return f"${sum(c.get('cost_usd', 0) for c in calls):.4f}, {max((c.get('latency_s', 0) for c in calls), default=0):.1f}s"


def describe(node: str, update: dict) -> str:
    calls = update.get("calls", [])
    if node == "research":
        b = update["evidence"]
        kinds = {}
        for i in b.items:
            kinds[i.kind] = kinds.get(i.kind, 0) + 1
        notes = f"; notes: {' / '.join(b.notes)}" if b.notes else ""
        return f"research   {len(b.items)} evidence items {kinds}{notes}"
    if node in ("bull", "bear"):
        return f"{node:10} {len(update[node].points)} points ({_cost(calls)})"
    if node == "judge":
        votes = ", ".join(f"{r} {n}" for r, n in sorted(update["votes"].items(), key=lambda kv: -kv[1]))
        check = "passed" if not update["errors"] else f"{len(update['errors'])} problem(s), revising"
        return f"judge      5 samples: {votes} -> {update['rating']}; number check {check} ({_cost(calls)})"
    if node == "revise":
        check = "passed" if not update["errors"] else f"still {len(update['errors'])} problem(s)"
        return f"revise     attempt {update['attempts']}: number check {check} ({_cost(calls)})"
    if node == "finalize":
        return "finalize   card ready"
    return node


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

    from agents.graph import stream
    from agents.llm import AnthropicLLM, Spend
    from agents.runlog import Run

    spend = Spend()
    run = Run(args.ticker, spend)
    try:
        for node, update in stream(args.ticker, AnthropicLLM(spend)):
            run.add(node, update)
            print("✓ " + describe(node, update), flush=True)
    except Exception as e:  # saved either way, so a failed run can be inspected
        run.error = f"{type(e).__name__}: {e}"
        print(f"✗ {run.error}", file=sys.stderr)
    path = run.save()
    if run.state.get("verdict"):
        print("\n" + card.render(run.state["verdict"]))
    print(f"\n{len(run.calls)} LLM calls, ${run.cost_usd:.4f}. Saved: {path}", file=sys.stderr)
    return 1 if run.error else 0


if __name__ == "__main__":
    raise SystemExit(main())
