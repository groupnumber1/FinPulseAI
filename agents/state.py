"""Shared LangGraph state passed between agent nodes.

Bull and Bear run in parallel and write to DIFFERENT keys, so no reducer is
needed. If you ever have two parallel nodes write the same key, annotate it
with a reducer (e.g. Annotated[list, operator.add]).
"""
from typing import TypedDict


class AnalysisState(TypedDict, total=False):
    # Input
    ticker: str
    question: str | None             # optional follow-up question from the UI

    # Research Agent output
    metrics: dict                     # from MCP get_company_metrics
    peer_comparison: dict             # from MCP compare_companies
    risk_diff: dict                   # from MCP get_risk_language_diff
    rag_context: list[str]            # definitions retrieved from /rag
    research_summary: str

    # Bull / Bear outputs
    bull_case: str
    bear_case: str

    # Judge output
    verdict: str                      # "bullish" | "bearish" | "neutral"
    confidence: float                 # 0-1
    judge_reasoning: str

    # Verifier output
    verified: bool
    verification_notes: str
