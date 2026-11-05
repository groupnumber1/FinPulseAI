"""Score a run: accuracy, latency, tokens and cost per strategy.

    uv run python presentation/analyze.py --run full

Writes results/<run>/summary.json and summary.md.

Latency per question assumes each round's agents run in parallel (as they do
in run_experiment.py): a round takes as long as its slowest agent, and rounds
run one after another.
"""
import argparse
import json
import statistics
from pathlib import Path

from run_experiment import N_AGENTS, ROUNDS, majority

HERE = Path(__file__).resolve().parent


def load(run_dir: Path, name: str):
    p = run_dir / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else None


def per_question_cost(rounds: list[dict], qid: str):
    calls = [o for r in rounds for o in r[qid]]
    return {
        "latency_s": sum(max(o["latency_s"] for o in r[qid]) for r in rounds),
        "tokens": sum(o["usage"]["input_tokens"] + o["usage"]["output_tokens"] for o in calls),
        "cost_usd": sum(o["cost_usd"] for o in calls),
        "llm_agent_runs": sum(not o.get("kept") for o in calls),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="full")
    args = ap.parse_args()
    run_dir = HERE / "results" / args.run
    questions = json.loads((run_dir / "questions.json").read_text())
    key = {q["id"]: q["answer"] for q in questions}
    template = {q["id"]: q["template"] for q in questions}
    r0 = load(run_dir, "round0")
    qids = list(key)

    rows = []

    # Single agent: each of the N round-0 agents scored on its own, then
    # averaged (the paper's single-agent baseline, mean +/- std over runs).
    per_agent = [sum(r0[q][i]["answer"] == key[q] for q in qids) / len(qids) for i in range(N_AGENTS)]
    single_costs = [{"latency_s": r0[q][i]["latency_s"],
                     "tokens": r0[q][i]["usage"]["input_tokens"] + r0[q][i]["usage"]["output_tokens"],
                     "cost_usd": r0[q][i]["cost_usd"], "llm_agent_runs": 1}
                    for q in qids for i in range(N_AGENTS)]
    rows.append(("Single agent", statistics.mean(per_agent), statistics.pstdev(per_agent), single_costs,
                 {t: statistics.mean(r0[q][i]["answer"] == key[q] for q in qids if template[q] == t
                                     for i in range(N_AGENTS)) for t in dict.fromkeys(template.values())}))

    def strategy(name, rounds):
        last = rounds[-1]
        correct = {q: majority([o["answer"] for o in last[q]]) == key[q] for q in qids}
        costs = [per_question_cost(rounds, q) for q in qids]
        by_t = {t: statistics.mean(correct[q] for q in qids if template[q] == t)
                for t in dict.fromkeys(template.values())}
        rows.append((name, statistics.mean(correct.values()), None, costs, by_t))

    strategy(f"Majority vote ({N_AGENTS} agents)", [r0])
    for prefix, label in (("mad", "Debate"), ("conf", "Debate, conformist")):
        rounds = [r0]
        for t in range(1, ROUNDS + 1):
            r = load(run_dir, f"{prefix}_r{t}")
            if r is None:
                break
            rounds.append(r)
            strategy(f"{label}, {t} round{'s' if t > 1 else ''}", list(rounds))

    # Paper Figure 4: mean agent accuracy per round (the martingale check), and
    # how often debate flipped an agent's answer each way.
    dynamics = {}
    for prefix in ("mad", "conf"):
        rounds = [r0] + [r for t in range(1, ROUNDS + 1) if (r := load(run_dir, f"{prefix}_r{t}"))]
        dynamics[prefix] = {
            "mean_agent_accuracy_by_round": [
                round(statistics.mean(o["answer"] == key[q] for q in qids for o in r[q]), 4) for r in rounds],
            "corrections": sum(a["answer"] != key[q] and b["answer"] == key[q]
                               for x, y in zip(rounds, rounds[1:]) for q in qids for a, b in zip(x[q], y[q])),
            "subversions": sum(a["answer"] == key[q] and b["answer"] != key[q]
                               for x, y in zip(rounds, rounds[1:]) for q in qids for a, b in zip(x[q], y[q])),
        }

    unparsed = sum(o["answer"] is None for name in ("round0", "mad_r1", "mad_r2", "conf_r1", "conf_r2")
                   if (r := load(run_dir, name)) for q in qids for o in r[q])

    summary = {"run": args.run, "questions": len(qids), "agents": N_AGENTS, "unparsed_answers": unparsed,
               "strategies": [], "dynamics": dynamics}
    lines = [f"# Results: {args.run} ({len(qids)} questions, {N_AGENTS} agents)", "",
             "| Strategy | Accuracy | Latency / question | Tokens / question | Cost / question | Agent runs / question |",
             "|---|---|---|---|---|---|"]
    for name, acc, std, costs, by_t in rows:
        m = {k: statistics.mean(c[k] for c in costs) for k in costs[0]}
        summary["strategies"].append({"name": name, "accuracy": round(acc, 4),
                                      "accuracy_std": None if std is None else round(std, 4),
                                      **{k: round(v, 6) for k, v in m.items()},
                                      "accuracy_by_template": {t: round(v, 4) for t, v in by_t.items()}})
        acc_s = f"{acc:.1%}" + (f" ± {std:.1%}" if std is not None else "")
        lines.append(f"| {name} | {acc_s} | {m['latency_s']:.1f}s | {m['tokens']:,.0f} | "
                     f"${m['cost_usd']:.4f} | {m['llm_agent_runs']:.1f} |")
    templates = list(dict.fromkeys(template.values()))
    lines += ["", "## Accuracy by question type", "",
              "| Strategy | " + " | ".join(templates) + " |", "|---" * (len(templates) + 1) + "|"]
    for name, _, _, _, by_t in rows:
        lines.append(f"| {name} | " + " | ".join(f"{by_t[t]:.0%}" for t in templates) + " |")
    lines += ["", "## Debate dynamics (paper Figure 4)", ""]
    for prefix, d in dynamics.items():
        lines.append(f"- {'Debate' if prefix == 'mad' else 'Conformist'}: mean agent accuracy by round "
                     f"{d['mean_agent_accuracy_by_round']}, corrections {d['corrections']}, "
                     f"subversions {d['subversions']}")
    lines.append(f"- Unparseable answers (counted wrong): {unparsed}")
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    (run_dir / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
