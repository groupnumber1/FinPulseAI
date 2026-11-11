"""The verdict pipeline as a LangGraph graph (Phase 4, step 1).

    research ─┬─> bull ─┬─> judge ─┬─> finalize          judge = 5 samples, majority
              └─> bear ─┘           ├─> revise ─┐        vote, then the number check
                                    │     ^     │        on the majority samples
                                    │     └─────┤
                                    └─> fail <──┘

- research: plain code over the warehouse tools (agents/research.py).
- bull, bear: one pass each, in parallel, on the same evidence; neither sees
  the other (no debate rounds: the Debate-or-Vote experiment found they cost
  ~5x and fixed about as many answers as they broke).
- judge: five independent samples in parallel; the majority rating wins and
  confidence is the agreement rate, measured rather than the model's guess.
- verify: every number checked in code (agents/verifier.py). The first
  majority sample that passes becomes the card; if none passes, revise asks
  the Judge to fix the listed problems, keeping the rating, at most
  MAX_REVISIONS times, then the run fails loudly instead of showing a card
  with wrong numbers.
"""
import operator
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from agents import prompts, verifier
from agents.llm import LLM
from agents.schemas import RATINGS_BY_CAUTION, Case, EvidenceBundle, JudgeVerdict, Verdict

JUDGE_SAMPLES = 5
MAX_REVISIONS = 2
EFFORT = {"bull": "low", "bear": "low", "judge": "medium", "revise": "medium"}


class VerificationFailed(RuntimeError):
    def __init__(self, ticker: str, errors: list[str]):
        super().__init__(f"{ticker}: verdict failed the number check after {MAX_REVISIONS} "
                         f"revision(s): " + "; ".join(errors[:5]))
        self.errors = errors


class State(TypedDict, total=False):
    ticker: str
    evidence: EvidenceBundle
    bull: Case
    bear: Case
    samples: list[JudgeVerdict]
    votes: dict[str, int]
    rating: str
    candidate: JudgeVerdict
    errors: list[str]
    attempts: int
    verdict: Verdict
    calls: Annotated[list[dict], operator.add]   # one record per LLM call, from parallel nodes too


def majority(ratings: list[str]) -> tuple[str, dict[str, int]]:
    """Most common rating; a tie goes to the more cautious rating."""
    votes = Counter(ratings)
    top = max(votes.values())
    winner = next(r for r in RATINGS_BY_CAUTION if votes.get(r) == top)
    return winner, dict(votes)


def confidence(votes: dict[str, int], rating: str) -> str:
    """5 of 5 agree = high, 4 of 5 = medium, 3 of 5 or fewer = low."""
    agree = votes.get(rating, 0) / sum(votes.values())
    return "high" if agree == 1 else "medium" if agree >= 0.8 else "low"


def build_graph(llm: LLM, gather: Callable[[str], dict] | None = None):
    """Compile the pipeline. `gather` defaults to agents.research.gather
    (injected in tests so they need no warehouse)."""
    if gather is None:
        from agents import research
        gather = research.gather
    system = prompts.load("system")[0]

    def ask(state: State, role: str, task: str, schema):
        return llm.structured(role=role, system=system, evidence=prompts.render_evidence(state["evidence"]),
                              task=task, schema=schema, effort=EFFORT[role.split("#")[0]])

    def research_node(state: State) -> dict:
        return {"evidence": EvidenceBundle(**gather(state["ticker"])), "attempts": 0}

    def bull_node(state: State) -> dict:
        case, call = ask(state, "bull", prompts.bull_task(), Case)
        return {"bull": case, "calls": [call]}

    def bear_node(state: State) -> dict:
        case, call = ask(state, "bear", prompts.bear_task(), Case)
        return {"bear": case, "calls": [call]}

    def judge_node(state: State) -> dict:
        task = prompts.judge_task(state["bull"], state["bear"])
        with ThreadPoolExecutor(max_workers=JUDGE_SAMPLES) as pool:
            results = list(pool.map(lambda n: ask(state, f"judge#{n}", task, JudgeVerdict),
                                    range(1, JUDGE_SAMPLES + 1)))
        samples = [verdict for verdict, _ in results]
        rating, votes = majority([s.rating for s in samples])
        candidate, errors = None, []
        for s in (s for s in samples if s.rating == rating):
            found = verifier.verify(s, state["evidence"])
            if not found:
                candidate, errors = s, []
                break
            if candidate is None:
                candidate, errors = s, found
        return {"samples": samples, "rating": rating, "votes": votes, "candidate": candidate,
                "errors": errors, "calls": [call for _, call in results]}

    def revise_node(state: State) -> dict:
        task = prompts.revise_task(state["bull"], state["bear"], state["candidate"], state["errors"])
        revised, call = ask(state, "revise", task, JudgeVerdict)
        errors = verifier.verify(revised, state["evidence"])
        if revised.rating != state["rating"]:
            errors.insert(0, f"the rating changed to {revised.rating!r}; it must stay {state['rating']!r}")
        return {"candidate": revised, "errors": errors, "attempts": state["attempts"] + 1,
                "calls": [call]}

    def after_check(state: State) -> str:
        if not state["errors"]:
            return "finalize"
        return "revise" if state["attempts"] < MAX_REVISIONS else "fail"

    def finalize_node(state: State) -> dict:
        bundle = state["evidence"]
        return {"verdict": Verdict(
            ticker=bundle.ticker, company=bundle.company, rating=state["rating"],
            votes=state["votes"], confidence=confidence(state["votes"], state["rating"]),
            verdict=state["candidate"], evidence=bundle, attempts=state["attempts"],
        )}

    def fail_node(state: State) -> dict:
        raise VerificationFailed(state["ticker"], state["errors"])

    g = StateGraph(State)
    for name, fn in (("research", research_node), ("bull", bull_node), ("bear", bear_node),
                     ("judge", judge_node), ("revise", revise_node),
                     ("finalize", finalize_node), ("fail", fail_node)):
        g.add_node(name, fn)
    g.add_edge(START, "research")
    g.add_edge("research", "bull")
    g.add_edge("research", "bear")
    g.add_edge(["bull", "bear"], "judge")
    g.add_conditional_edges("judge", after_check, ["finalize", "revise", "fail"])
    g.add_conditional_edges("revise", after_check, ["finalize", "revise", "fail"])
    g.add_edge("finalize", END)
    g.add_edge("fail", END)
    return g.compile()


def stream(ticker: str, llm: LLM, gather: Callable[[str], dict] | None = None):
    """Run the pipeline, yielding (node name, that node's update) as each
    step finishes, for the terminal and Streamlit views. A failed number
    check raises VerificationFailed from the last step."""
    for chunk in build_graph(llm, gather).stream({"ticker": ticker.upper()}, stream_mode="updates"):
        for node, update in chunk.items():
            yield node, update or {}


def analyze(ticker: str, llm: LLM, gather: Callable[[str], dict] | None = None) -> tuple[Verdict, list[dict]]:
    """Run the pipeline for one ticker: (verified verdict, LLM call records)."""
    state = build_graph(llm, gather).invoke({"ticker": ticker.upper()})
    return state["verdict"], state.get("calls", [])
