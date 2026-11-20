# Task: the golden-facts eval

Phase 5 of [docs/roadmap.md](../roadmap.md). Costs $0 (no Claude API calls).
Target: Nov 19, 2026.

## Why

The verifier proves every number on a verdict card matches *our data*. It
can't tell whether our data is right. The golden-facts eval checks both
against facts read **by hand from the SEC filings**:

1. **Data check:** the warehouse matches the filings (catches pipeline bugs).
2. **Card check:** the saved verdict cards agree with those facts (catches bad
   conclusions, e.g. a money-losing company rated "healthy").

## Setup

```bash
git checkout main && git pull
git checkout -b eval/golden-facts
```

Add `SNOWFLAKE_VERDICT_ROLE=FINPULSEAI_VERDICT_RW` to `.env` (reads the saved
cards). A "not authorized" error means the role needs granting to your
Snowflake user: ask Shareena.

## 1. `evals/golden_facts.csv`

At least 2 facts per company (3–4 is better), for all 12 companies.

| column | example | meaning |
|---|---|---|
| `ticker` | `BA` | |
| `fact_id` | `BA-1` | |
| `fiscal_label` | `FY2026 Q3` | the quarter, in our labels |
| `field` | `net_income` | a name from `FINANCIAL_FIELDS` in `src/agents/research.py`, or `rating` |
| `check` | `value`, `negative`, `positive`, `greater_than`, `less_than`, `not_rating`, `rating_in` | the test |
| `expected` | `-116000000` | whole US dollars; ratios as fractions (0.05 = 5%); ratings like `healthy\|watch` |
| `tolerance` | `0.01` | allowed relative difference for `value`; blank otherwise |
| `source_url` | the 10-Q/10-K on sec.gov | where you checked it by hand |
| `note` | `Income statement, p. 4` | |

Add one rating fact per company, e.g. Boeing `not_rating healthy`.

How to find the facts:

1. See what our data says and which quarter is latest (free):
   `uv run --env-file .env python src/agents/run.py BA --evidence-only`.
   Each quarter (F1 = latest) shows its SEC filing link.
2. Open that filing and **read the number yourself**. Never copy it from our
   output: the check must be independent.
3. Prefer facts that drive the verdict: revenue, net income (and whether it's
   a loss), cash, long-term debt, equity. Include the tricky cases in
   [data_notes.md](../data_notes.md):
   - TGT: liabilities are derived, because none are reported.
   - V: several share classes.
   - PTON: older debt figures are missing.
   - INTC: no risk-factor text.
4. If our data and the filing disagree, note it and report it. Don't change
   the pipeline.

## 2. `evals/run_golden_facts.py`

`uv run --env-file .env python evals/run_golden_facts.py`

1. Reads the golden facts.
2. **Data check:** `tools.warehouse.get_financial_history(ticker, 8)`, the row
   with that `fiscal_label`, then the check: pass, fail or missing.
3. **Card check:** each company's newest saved verdict from
   `FINPULSEAI.APP.AGENT_VERDICTS` (see `src/agents/verdict_store.py`).
   - Rating facts pass or fail.
   - Any card figure citing the same field and quarter matches the golden
     value (figures carry `evidence_id`, `field`, `as_written`).
   - `agents.verifier.verify(verdict, bundle)` returns `[]`.
   - Grounded points: the share of points citing at least one evidence id.
4. Prints, and saves as `docs/evals/golden_facts_<YYYY-MM-DD>.md`:

   | ticker | data facts | card facts | rating ok | verifier | grounded points |
   |---|---|---|---|---|---|

5. Unit tests for the check logic in a new `tests/test_eval.py` (fake rows, no
   Snowflake), in the style of `tests/test_agents.py`.

## Rules

1. Only add new files: `evals/`, `docs/evals/`, `tests/test_eval.py`. Don't
   edit `src/agents/`, the prompts, `README.md` or `docs/roadmap.md` (a prompt
   change also stops every saved card from being reused). Ask Shareena
   instead.
2. No Claude API calls. Ask before generating fresh cards (12 ≈ $0.25).
3. Never commit `.env` or key files; never paste keys in chat.
4. `uv run python -m unittest discover tests` must pass before every push.
5. No Claude co-author lines in commits.
6. Push the branch and open a PR to `main`.
