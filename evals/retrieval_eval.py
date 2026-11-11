"""Retrieval check for search_risk_factors (Phase 3 of docs/roadmap.md).

Each question in retrieval_questions.json names a risk that a company's
latest 10-K is known to discuss, plus terms a relevant passage must contain.
A question is a hit when any of the top 3 passages contains one of those terms
(whole words, case-insensitive, so "AI" doesn't match "maintain").

Run from the repo root:  uv run --env-file .env python evals/retrieval_eval.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from tools.warehouse import search_risk_factors  # noqa: E402

TOP_K = 3
PASS_THRESHOLD = 0.8


def main() -> int:
    questions = json.loads((ROOT / "evals" / "retrieval_questions.json").read_text())
    hits = 0
    for q in questions:
        passages = search_risk_factors(q["ticker"], q["question"], k=TOP_K)
        pattern = re.compile(r"\b(" + "|".join(map(re.escape, q["expect_any"])) + r")\b", re.IGNORECASE)
        rank = next((i + 1 for i, p in enumerate(passages) if pattern.search(p["passage_text"])), None)
        hits += rank is not None
        best = passages[0] if passages else {}
        print(f"{'HIT ' if rank else 'MISS'} {q['ticker']:5} rank={rank or '-'}  sim={best.get('similarity', 0):.3f}  "
              f"{best.get('fiscal_label', '')}  | {q['question']}")
        if not rank and best:
            print(f"      top passage: {best['passage_text'][:140]!r}")
    score = hits / len(questions)
    print(f"\n{hits}/{len(questions)} questions have a relevant passage in the top {TOP_K} "
          f"({score:.0%}; target {PASS_THRESHOLD:.0%})")
    return 0 if score >= PASS_THRESHOLD else 1


if __name__ == "__main__":
    sys.exit(main())
