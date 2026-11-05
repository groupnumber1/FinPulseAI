# Mid-term research paper: Debate or Vote

Paper: Choi, Zhu & Li, *Debate or Vote: Which Yields Better Decisions in
Multi-Agent Large Language Models?*, NeurIPS 2025 ([arXiv:2508.17536](https://arxiv.org/abs/2508.17536)).

The paper finds that most of the gain credited to multi-agent debate comes from
majority voting, and proves that plain debate leaves an agent's expected
belief in the right answer unchanged (a martingale). This folder tests that
claim on FinPulseAI: agents answer questions about the 12 companies by calling
the project's warehouse tools (`src/tools/warehouse.py`).

## The experiment

| Strategy | In the paper |
|---|---|
| 1 agent | Single-agent baseline (before) |
| 5 agents, majority vote | Majority Voting |
| 5 agents, debate rounds | Decentralized MAD |
| Debate where agents matching the majority keep their answer | MAD-Conformist (Section 5.2) |

Measured per strategy: accuracy, latency per question, tokens/cost.

## Question set

`questions.json` has 60 multiple-choice questions in six types (10 each), from
one lookup to multi-quarter counting and cross-company comparisons. Answers are
computed from the warehouse through the same tool the agents call, so the key
is exact. Each question names its quarters explicitly, so the key doesn't go
stale when new filings land. Answers are balanced within each type, so always
guessing one option can't score well.

```bash
uv run --env-file .env python presentation/build_questions.py   # regenerate
```

## Status

- [x] Question sets: easy and hard, 60 each, answer keys verified against the stored evidence
- [x] Agent with tool use (`agent.py`, `llm.py`)
- [x] Strategies + experiment runner (`run_experiment.py`), scoring (`analyze.py`)
- [x] Demo page, replaying saved runs with no API calls:
      `uv run streamlit run presentation/demo_app.py`
- [ ] Slides

## Runs (results/)

| Run | Agents | Questions | Use |
|---|---|---|---|
| `easy_no_tools` | from memory | easy | Part A: the paper's regime |
| `full` | warehouse tools | easy | Part B |
| `hard` | warehouse tools | hard | Part B |
| `*_max2000` | from memory | easy / hard | superseded: a 2,000-token cap cut many answers off |
| `trial` | warehouse tools | first 6 easy | pipeline check |

Total API spend for all runs: about $5.93.
