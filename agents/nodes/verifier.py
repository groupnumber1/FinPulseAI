"""Verifier Agent.

TODO: check every numeric claim in bull_case / bear_case / judge_reasoning
against the actual metrics in state (re-query MCP tools if needed). Flag
hallucinated or mis-stated numbers. Set verified + verification_notes.
Decide: if verification fails, do we lower confidence, or loop back to Judge?
"""
from agents.state import AnalysisState


def verifier_node(state: AnalysisState) -> dict:
    raise NotImplementedError
