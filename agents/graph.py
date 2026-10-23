"""LangGraph wiring.

    START -> research -> ┬-> bull -┬-> judge -> verifier -> END
                         └-> bear -┘

Bull and Bear fan out from Research and run in parallel; Judge waits for both.
"""
from langgraph.graph import END, START, StateGraph

from agents.nodes.bear import bear_node
from agents.nodes.bull import bull_node
from agents.nodes.judge import judge_node
from agents.nodes.research import research_node
from agents.nodes.verifier import verifier_node
from agents.state import AnalysisState


def build_graph():
    g = StateGraph(AnalysisState)

    g.add_node("research", research_node)
    g.add_node("bull", bull_node)
    g.add_node("bear", bear_node)
    g.add_node("judge", judge_node)
    g.add_node("verifier", verifier_node)

    g.add_edge(START, "research")
    g.add_edge("research", "bull")
    g.add_edge("research", "bear")
    g.add_edge(["bull", "bear"], "judge")  # join: runs once both have finished
    g.add_edge("judge", "verifier")
    g.add_edge("verifier", END)

    # TODO: optional conditional edge verifier -> judge on failed verification.
    return g.compile()


def run_analysis(ticker: str, question: str | None = None) -> AnalysisState:
    return build_graph().invoke({"ticker": ticker, "question": question})
