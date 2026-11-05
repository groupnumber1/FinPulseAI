"""Build the multiple-choice question set for the Debate-or-Vote experiment.

Every answer is computed from the warehouse, through the same
get_financial_history tool the agents call, so the answer key is exact and
matches what an agent can see. Each question names its fiscal quarters
explicitly ("FY2026 Q3", never "latest"), so the key stays valid as new
filings arrive.

Two sets:
  easy  questions.json       one to four lookups per question
  hard  questions_hard.json  multi-step arithmetic over 4-8 quarters, and
                             fiscal-vs-calendar quarter traps

Run from the repo root:
    uv run --env-file .env python presentation/build_questions.py --set easy
    uv run --env-file .env python presentation/build_questions.py --set hard
"""
import argparse
import json
import random
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
from extract.config import TICKERS  # noqa: E402
from tools.warehouse import MAX_QUARTERS, get_financial_history  # noqa: E402

HERE = Path(__file__).resolve().parent
PER_TEMPLATE = 10
SEED = 7
LETTERS = "ABCDE"
# Skip near-ties: a question whose answer hinges on a rounding difference
# tests the data, not the reasoning.
MIN_RELATIVE_GAP = 0.005
MIN_MARGIN_GAP_PP = 0.25


def _q(template, question, options, answer, evidence):
    return {
        "template": template,
        "question": question,
        "options": options,
        "answer": LETTERS[options.index(answer)],
        "evidence": evidence,
    }


def _clear_winner(values: list[float]) -> bool:
    top, second = sorted(values, reverse=True)[:2]
    return abs(top - second) > MIN_RELATIVE_GAP * max(abs(top), 1e-9)


def _year_ago_pairs(hist):
    by_label = {(r["fiscal_year"], r["fiscal_quarter"]): r for r in hist}
    return [(r, by_label[(r["fiscal_year"] - 1, r["fiscal_quarter"])]) for r in hist
            if (r["fiscal_year"] - 1, r["fiscal_quarter"]) in by_label]


def _windows(hist):
    """Every run of four consecutive quarters, oldest first."""
    ordered = sorted(hist, key=lambda r: r["period_end_date"])
    return [ordered[i:i + 4] for i in range(len(ordered) - 3)]


def yoy_direction(t, hist, rng):
    """Easy: one lookup and a comparison."""
    return [
        _q("yoy_direction",
           f"Was {t}'s revenue in {r['fiscal_label']} higher or lower than in {p['fiscal_label']}?",
           ["Higher", "Lower"],
           "Higher" if r["revenue"] > p["revenue"] else "Lower",
           {r["fiscal_label"]: r["revenue"], p["fiscal_label"]: p["revenue"]})
        for r, p in _year_ago_pairs(hist)
        if r["revenue"] and p["revenue"] and _clear_winner([r["revenue"], p["revenue"]])
    ]


def cash_vs_income(t, hist, rng):
    """Medium: two figures from one quarter."""
    return [
        _q("cash_vs_income",
           f"In {r['fiscal_label']}, was {t}'s operating cash flow larger than its net income?",
           ["Yes", "No"],
           "Yes" if r["operating_cash_flow"] > r["net_income"] else "No",
           {"operating_cash_flow": r["operating_cash_flow"], "net_income": r["net_income"]})
        for r in hist
        if r["operating_cash_flow"] is not None and r["net_income"] is not None
        and _clear_winner([r["operating_cash_flow"], r["net_income"]])
    ]


def count_losses(t, hist, rng):
    """Hard: four quarters, count a condition."""
    return [
        _q("count_losses",
           f"In the four fiscal quarters {w[0]['fiscal_label']} through {w[-1]['fiscal_label']}, "
           f"in how many quarters did {t} report a net loss?",
           ["0", "1", "2", "3", "4"],
           str(sum(r["net_income"] < 0 for r in w)),
           {r["fiscal_label"]: r["net_income"] for r in w})
        for w in _windows(hist) if all(r["net_income"] is not None for r in w)
    ]


def peak_quarter(t, hist, rng):
    """Hard: four quarters, find the maximum."""
    out = []
    for w in _windows(hist):
        if any(r["revenue"] is None for r in w) or not _clear_winner([r["revenue"] for r in w]):
            continue
        options = [r["fiscal_label"] for r in w]
        rng.shuffle(options)
        out.append(_q("peak_quarter",
                      f"Which of these quarters had {t}'s highest revenue: {', '.join(options)}?",
                      options,
                      max(w, key=lambda r: r["revenue"])["fiscal_label"],
                      {r["fiscal_label"]: r["revenue"] for r in w}))
    return out


MARGIN_BUCKETS = ["Fell more than 5 percentage points", "Fell 0 to 5 percentage points",
                  "Rose 0 to 5 percentage points", "Rose more than 5 percentage points"]


def margin_change(t, hist, rng):
    """Hard: a derived quantity, in percentage points, bucketed."""
    out = []
    for r, p in _year_ago_pairs(hist):
        if r["operating_margin"] is None or p["operating_margin"] is None:
            continue
        change_pp = (r["operating_margin"] - p["operating_margin"]) * 100
        # Away from the bucket edges (-5, 0, +5).
        if min(abs(change_pp - edge) for edge in (-5, 0, 5)) <= MIN_MARGIN_GAP_PP:
            continue
        bucket = 0 if change_pp < -5 else 1 if change_pp < 0 else 2 if change_pp < 5 else 3
        out.append(_q("margin_change",
                      f"How did {t}'s operating margin change from {p['fiscal_label']} to {r['fiscal_label']}?",
                      MARGIN_BUCKETS,
                      MARGIN_BUCKETS[bucket],
                      {p["fiscal_label"]: p["operating_margin"], r["fiscal_label"]: r["operating_margin"],
                       "change_pp": round(change_pp, 2)}))
    return out


def compare_three(tickers, histories, rng):
    """Medium: three companies, one metric each."""
    metric, label = rng.choice([("operating_margin", "operating margin"), ("net_margin", "net margin"),
                                ("current_ratio", "current ratio")])
    picks = {}
    for t in tickers:
        rows = [r for r in histories[t][:8] if r[metric] is not None]
        if not rows:
            return None
        picks[t] = rng.choice(rows)
    if not _clear_winner([r[metric] for r in picks.values()]):
        return None
    best = max(picks, key=lambda t: picks[t][metric])
    named = ", ".join(f"{t} in {r['fiscal_label']}" for t, r in picks.items())
    return _q(
        "compare_three",
        f"Which company had the highest {label}: {named}?",
        list(picks),
        best,
        {t: {"fiscal_label": r["fiscal_label"], metric: r[metric]} for t, r in picks.items()},
    )


# --- Hard set -------------------------------------------------------------

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def _money(v: float) -> str:
    sign = "-" if v < 0 else ""
    v = abs(v)
    return f"{sign}${v / 1e9:,.2f}B" if v >= 1e9 else f"{sign}${v / 1e6:,.0f}M"


def _range_options(value: float, rng) -> tuple[list[str], str] | None:
    """Four adjacent, equal-width ranges with `value` inside one of them,
    at least 20% of a width away from either edge."""
    width = max(abs(value) * 0.2, 5e7)
    position = rng.randrange(4)
    low = value - width * (position + rng.uniform(0.2, 0.8))
    edges = [low + width * i for i in range(5)]
    options = [f"{_money(edges[i])} to {_money(edges[i + 1])}" for i in range(4)]
    if len(set(options)) < 4:
        return None
    return options, options[position]


def sum_net_income(t, hist, rng):
    """Add four quarters, signs included."""
    out = []
    for w in _windows(hist):
        if any(r["net_income"] is None for r in w):
            continue
        total = sum(r["net_income"] for r in w)
        made = _range_options(total, rng)
        if made:
            options, answer = made
            out.append(_q("sum_net_income",
                          f"What was {t}'s total net income over the four quarters "
                          f"{w[0]['fiscal_label']} through {w[-1]['fiscal_label']} combined?",
                          options, answer,
                          {**{r["fiscal_label"]: r["net_income"] for r in w}, "total": total}))
    return out


def biggest_jump(t, hist, rng):
    """Five quarter-to-quarter differences, pick the largest."""
    ordered = sorted(hist, key=lambda r: r["period_end_date"])
    out = []
    for i in range(len(ordered) - 5):
        w = ordered[i:i + 6]
        if any(r["revenue"] is None for r in w):
            continue
        steps = [(a, b, b["revenue"] - a["revenue"]) for a, b in zip(w, w[1:])]
        if not _clear_winner([d for _, _, d in steps]) or max(d for _, _, d in steps) <= 0:
            continue
        best = max(steps, key=lambda s: s[2])
        options = [f"{a['fiscal_label']} to {b['fiscal_label']}" for a, b, _ in steps]
        out.append(_q("biggest_jump",
                      f"Across {w[0]['fiscal_label']} through {w[-1]['fiscal_label']}, between which two "
                      f"consecutive quarters did {t}'s revenue increase by the most dollars?",
                      options, f"{best[0]['fiscal_label']} to {best[1]['fiscal_label']}",
                      {r["fiscal_label"]: r["revenue"] for r in w}))
    return out


def average_margin(t, hist, rng):
    """Two four-quarter averages, compare."""
    ordered = sorted(hist, key=lambda r: r["period_end_date"])
    out = []
    for i in range(len(ordered) - 7):
        a, b = ordered[i:i + 4], ordered[i + 4:i + 8]
        if any(r["operating_margin"] is None for r in a + b):
            continue
        avg_a = statistics.mean(r["operating_margin"] for r in a)
        avg_b = statistics.mean(r["operating_margin"] for r in b)
        if abs(avg_a - avg_b) * 100 <= MIN_MARGIN_GAP_PP:
            continue
        out.append(_q("average_margin",
                      f"Was {t}'s average operating margin (the simple average of the four quarterly "
                      f"margins) higher over {b[0]['fiscal_label']} through {b[-1]['fiscal_label']} "
                      f"than over {a[0]['fiscal_label']} through {a[-1]['fiscal_label']}?",
                      ["Yes", "No"], "Yes" if avg_b > avg_a else "No",
                      {"earlier": {r["fiscal_label"]: r["operating_margin"] for r in a},
                       "later": {r["fiscal_label"]: r["operating_margin"] for r in b},
                       "earlier_avg": avg_a, "later_avg": avg_b}))
    return out


NET_MARGIN_THRESHOLD = 0.10
COUNT_BUCKETS = ["0 or 1", "2 or 3", "4 or 5", "6, 7 or 8"]


def count_margin_above(t, hist, rng):
    """Eight quarters, a derived condition, count it."""
    ordered = sorted(hist, key=lambda r: r["period_end_date"])
    out = []
    for i in range(len(ordered) - 7):
        w = ordered[i:i + 8]
        if any(r["net_margin"] is None or abs(r["net_margin"] - NET_MARGIN_THRESHOLD) * 100 <= 0.3
               for r in w):
            continue
        n = sum(r["net_margin"] > NET_MARGIN_THRESHOLD for r in w)
        out.append(_q("count_margin_above",
                      f"In the eight quarters {w[0]['fiscal_label']} through {w[-1]['fiscal_label']}, "
                      f"in how many quarters was {t}'s net margin above 10%?",
                      COUNT_BUCKETS, COUNT_BUCKETS[min(n // 2, 3)],
                      {**{r["fiscal_label"]: r["net_margin"] for r in w}, "count": n}))
    return out


def two_year_growth(tickers, histories, rng):
    """Four companies, eight lookups, four growth rates, pick the highest."""
    picks = {}
    for t in tickers:
        by_label = {(r["fiscal_year"], r["fiscal_quarter"]): r for r in histories[t]}
        pairs = [(r, by_label[(r["fiscal_year"] - 2, r["fiscal_quarter"])]) for r in histories[t][:8]
                 if (r["fiscal_year"] - 2, r["fiscal_quarter"]) in by_label
                 and r["revenue"] and by_label[(r["fiscal_year"] - 2, r["fiscal_quarter"])]["revenue"]]
        if not pairs:
            return None
        picks[t] = rng.choice(pairs)
    growth = {t: r["revenue"] / p["revenue"] - 1 for t, (r, p) in picks.items()}
    top, second = sorted(growth.values(), reverse=True)[:2]
    if top - second <= 0.01:
        return None
    named = "; ".join(f"{t} from {p['fiscal_label']} to {r['fiscal_label']}" for t, (r, p) in picks.items())
    return _q("two_year_growth",
              f"Which company's quarterly revenue grew by the highest percentage over these two-year "
              f"spans: {named}?",
              list(picks), max(growth, key=growth.get),
              {t: {"from": p["revenue"], "to": r["revenue"], "growth": growth[t]} for t, (r, p) in picks.items()})


def calendar_quarter(tickers, histories, rng):
    """Fiscal labels differ by company; the question names a calendar month."""
    month = rng.choice(sorted({r["period_end_date"][:7] for t in tickers for r in histories[t]}))
    rows = {}
    for t in tickers:
        match = [r for r in histories[t] if r["period_end_date"][:7] == month and r["net_margin"] is not None]
        if len(match) != 1:
            return None
        rows[t] = match[0]
    # Only a trap if the companies label that quarter differently.
    if len({r["fiscal_label"] for r in rows.values()}) < 2 or not _clear_winner(
            [r["net_margin"] for r in rows.values()]):
        return None
    year, m = month.split("-")
    return _q("calendar_quarter",
              f"Consider the fiscal quarter of each company that ended in {MONTHS[int(m) - 1]} {year}. "
              f"Which had the highest net margin in that quarter: {', '.join(rows)}?",
              list(rows), max(rows, key=lambda t: rows[t]["net_margin"]),
              {t: {"fiscal_label": r["fiscal_label"], "period_end_date": r["period_end_date"],
                   "net_margin": r["net_margin"]} for t, r in rows.items()})


SETS = {
    "easy": ("questions.json", (yoy_direction, cash_vs_income, count_losses, peak_quarter, margin_change),
             ((compare_three, 3, False),)),
    "hard": ("questions_hard.json", (sum_net_income, biggest_jump, average_margin, count_margin_above),
             ((two_year_growth, 4, True), (calendar_quarter, 3, True))),
}


def _balanced_pick(candidates: list[dict], rng) -> list[dict]:
    """PER_TEMPLATE questions, taking each answer in turn so no single answer
    dominates (most of these companies grow, so a raw sample is ~90% "Higher"
    and always guessing it would score 90%). Within an answer, prefer a
    company not used yet."""
    rng.shuffle(candidates)
    by_answer = {}
    for q in candidates:
        by_answer.setdefault(q["answer"], []).append(q)
    picked, used = [], set()
    while len(picked) < PER_TEMPLATE and any(by_answer.values()):
        for answer in sorted(by_answer):
            pool = by_answer[answer]
            if not pool or len(picked) == PER_TEMPLATE:
                continue
            q = next((q for q in pool if q["ticker"] not in used), pool[0])
            pool.remove(q)
            picked.append(q)
            used.add(q["ticker"])
    return picked


def build(single_company, multi_company) -> list[dict]:
    rng = random.Random(SEED)
    histories = {t: get_financial_history(t, MAX_QUARTERS) for t in TICKERS}
    questions = []
    for template in single_company:
        candidates = []
        for t in TICKERS:
            for q in template(t, histories[t], rng):
                candidates.append({**q, "ticker": t})
        questions += _balanced_pick(candidates, rng)
    for template, n_companies, balanced in multi_company:
        if not balanced:
            # The easy set's original selection: first PER_TEMPLATE that work.
            # Kept as-is so questions.json (and its saved results) regenerate exactly.
            made, attempts = [], 0
            while len(made) < PER_TEMPLATE and attempts < 200:
                attempts += 1
                q = template(rng.sample(TICKERS, n_companies), histories, rng)
                if q:
                    made.append({**q, "ticker": ",".join(q["options"])})
            questions += made
            continue
        candidates = []
        for _ in range(400):
            q = template(rng.sample(TICKERS, n_companies), histories, rng)
            if q and q["question"] not in {c["question"] for c in candidates}:
                candidates.append({**q, "ticker": ",".join(q["options"])})
        questions += _balanced_pick(candidates, rng)
    for i, q in enumerate(questions, 1):
        q["id"] = f"q{i:02d}"
    return questions


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=SETS, default="easy")
    filename, single_company, multi_company = SETS[ap.parse_args().set]
    OUT = HERE / filename
    qs = build(single_company, multi_company)
    OUT.write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seed": SEED,
        "count": len(qs),
        "questions": qs,
    }, indent=2) + "\n")
    print(f"Wrote {len(qs)} questions to {OUT.relative_to(REPO_ROOT)}")
