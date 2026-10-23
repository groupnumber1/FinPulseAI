"""Bull Agent - runs in parallel with Bear.

TODO: given research_summary + metrics, argue the strongest case FOR the company.
Every claim must cite a specific metric from state so the Verifier can check it.
"""
from agents.state import AnalysisState


def bull_node(state: AnalysisState) -> dict:
    # Return only the key this node owns: {"bull_case": ...}
    raise NotImplementedError
