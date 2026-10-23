"""Research Agent.

TODO:
- Call MCP tools: get_company_metrics(ticker), compare_companies([ticker, peers...]),
  get_risk_language_diff(ticker).
- Query the RAG retriever (rag.retriever) for definitions of any XBRL concepts /
  terms that show up in the metrics, so downstream agents interpret them correctly.
- Produce a neutral, factual research_summary. No opinion - that's Bull/Bear's job.
"""
from agents.state import AnalysisState


def research_node(state: AnalysisState) -> dict:
    raise NotImplementedError
