"""MCP tool: get_risk_language_diff.

TODO: return risk_language_delta history for a ticker, plus (optionally) a
summary of what changed between the two most recent filings.
"""
from mcp_tools.snowflake_client import MART_TABLE, query


def get_risk_language_diff(ticker: str) -> dict:
    """Get how much a company's Risk Factors (Item 1A) language changed vs. prior filings.

    Args:
        ticker: Stock ticker, e.g. "CCL".
    """
    raise NotImplementedError
