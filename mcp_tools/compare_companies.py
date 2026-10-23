"""MCP tool: compare_companies.

TODO: return the latest row per ticker from fct_company_health for side-by-side comparison,
optionally restricted to a subset of metrics.
"""
from mcp_tools.snowflake_client import MART_TABLE, query


def compare_companies(tickers: list[str], metrics: list[str] | None = None) -> dict:
    """Compare the latest financial ratios across multiple companies.

    Args:
        tickers: List of tickers to compare.
        metrics: Optional subset of metric column names. Validate against an allowlist
                 before using in SQL (column names can't be bound parameters).
    """
    raise NotImplementedError
