"""Bear Agent - runs in parallel with Bull.

TODO: given research_summary + metrics + risk_diff, argue the strongest case
AGAINST the company. Cite specific metrics / risk-language changes.
"""
from agents.state import AnalysisState


def bear_node(state: AnalysisState) -> dict:
    # Return only the key this node owns: {"bear_case": ...}
    raise NotImplementedError
