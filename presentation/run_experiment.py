"""Run the Debate-or-Vote experiment over presentation/questions.json.

Rounds (N agents each, run in parallel):
  round0          every agent answers independently   -> single agent, majority vote
  mad_r1, mad_r2  vanilla debate (paper's Decentralized MAD, prompt from Appendix B.1)
  conf_r1, conf_r2  MAD-Conformist (Section 5.2): an agent whose last answer matched
                    the majority keeps it; only the others debate

Each round is saved to results/<run>/<round>.json as soon as it finishes, and
a rerun loads finished rounds instead of paying for them again.

Run from the repo root:
    uv run --env-file .env python presentation/run_experiment.py --limit 5 --run trial
    uv run --env-file .env python presentation/run_experiment.py --run full
    uv run --env-file .env python presentation/run_experiment.py --questions questions_hard.json --run hard
    uv run --env-file .env python presentation/run_experiment.py --no-tools --run easy_no_tools
"""
import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import agent  # noqa: E402

N_AGENTS = 5
ROUNDS = 2
WORKERS = 20

DEBATE_TEMPLATE = """These are the recent opinions from other agents:
{others}
This was your most recent opinion:
{own}

Use these opinions carefully as additional advice to revise your recent opinion to give your final answer to the question:
{question}

Make sure to state your final answer in curly brackets at the very end of your response, just like: "{{final answer: (A)}}"."""


def majority(answers: list[str | None]) -> str | None:
    """Most common answer; a tie goes to the tied answer given first (agent
    order). Unparseable answers don't vote."""
    counts = Counter(a for a in answers if a)
    if not counts:
        return None
    top = max(counts.values())
    return next(a for a in answers if a and counts[a] == top)


def debate_prompt(q: dict, prev: list[dict], i: int) -> str:
    others = "\n".join(f"One of the agents' response:\n{p['text']}\n" for j, p in enumerate(prev) if j != i)
    return DEBATE_TEMPLATE.format(others=others, own=prev[i]["text"], question=agent.format_question(q))


def run_round(path: Path, jobs: dict) -> dict:
    """jobs: {qid: [prompt or a kept result dict, ...]} -> {qid: [result, ...]}"""
    if path.exists():
        print(f"  {path.name}: loaded (already run)")
        return json.loads(path.read_text())
    flat = [(qid, i, job) for qid, row in jobs.items() for i, job in enumerate(row)]
    to_call = [(qid, i, job) for qid, i, job in flat if isinstance(job, str)]
    with ThreadPoolExecutor(WORKERS) as pool:
        outputs = list(pool.map(lambda t: agent.run(t[2]), to_call))
    results = {qid: [None] * len(row) for qid, row in jobs.items()}
    for (qid, i, _), out in zip(to_call, outputs):
        results[qid][i] = out
    for qid, i, job in flat:
        if not isinstance(job, str):
            results[qid][i] = job
    path.write_text(json.dumps(results, indent=1))
    spent = sum(o["cost_usd"] for o in outputs)
    print(f"  {path.name}: {len(to_call)} agent calls, ${spent:.4f}")
    return results


def kept(prev: dict) -> dict:
    return {**prev, "kept": True, "tool_calls": 0, "latency_s": 0.0,
            "usage": {"input_tokens": 0, "output_tokens": 0}, "cost_usd": 0.0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="full")
    ap.add_argument("--questions", default="questions.json")
    ap.add_argument("--limit", type=int, default=None, help="only the first N questions")
    ap.add_argument("--no-tools", action="store_true", help="closed-book: agents answer from memory")
    ap.add_argument("--rounds", type=int, default=ROUNDS, help="debate rounds (0 = independent answers only)")
    args = ap.parse_args()

    questions = json.loads((HERE / args.questions).read_text())["questions"][:args.limit]
    qs = {q["id"]: q for q in questions}
    out_dir = HERE / "results" / args.run
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "questions.json").write_text(json.dumps(questions, indent=1))

    agent.USE_TOOLS = not args.no_tools
    print(f"{len(qs)} questions x {N_AGENTS} agents, model {agent.MODEL}, "
          f"{'with warehouse tools' if agent.USE_TOOLS else 'no tools (closed-book)'}")
    if agent.USE_TOOLS:
        agent.warm_cache()
    config = {"model": agent.MODEL, "tools": agent.USE_TOOLS, "temperature": agent.TEMPERATURE,
              "max_tokens": agent.MAX_TOKENS, "agents": N_AGENTS, "rounds": args.rounds,
              "questions": args.questions}
    if not (out_dir / "config.json").exists():
        (out_dir / "config.json").write_text(json.dumps(config, indent=1))

    r0 = run_round(out_dir / "round0.json",
                   {qid: [agent.format_question(q)] * N_AGENTS for qid, q in qs.items()})

    prev = r0
    for t in range(1, args.rounds + 1):
        prev = run_round(out_dir / f"mad_r{t}.json",
                         {qid: [debate_prompt(qs[qid], prev[qid], i) for i in range(N_AGENTS)] for qid in qs})

    prev = r0
    for t in range(1, args.rounds + 1):
        jobs = {}
        for qid in qs:
            maj = majority([p["answer"] for p in prev[qid]])
            jobs[qid] = [kept(p) if p["answer"] == maj else debate_prompt(qs[qid], prev[qid], i)
                         for i, p in enumerate(prev[qid])]
        prev = run_round(out_dir / f"conf_r{t}.json", jobs)


if __name__ == "__main__":
    main()
