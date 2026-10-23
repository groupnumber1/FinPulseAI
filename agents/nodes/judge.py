"""Judge Agent - waits for BOTH Bull and Bear.

TODO: weigh bull_case vs bear_case against the research data and output
verdict, confidence (0-1), and judge_reasoning. Use structured output so the
fields are reliably parseable.
"""
from agents.state import AnalysisState


def judge_node(state: AnalysisState) -> dict:
    raise NotImplementedError
