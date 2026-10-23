"""MCP tool: get_company_metrics.

TODO: return the latest (or last N) rows of fct_company_health for one ticker.
"""
from mcp_tools.snowflake_client import MART_TABLE, query


def get_company_metrics(ticker: str, periods: int = 4) -> dict:
    """Get financial ratios + risk-language delta for a company's most recent filings.

    Args:
        ticker: Stock ticker, e.g. "AAPL".
        periods: Number of most recent filings to return.
    """
    # TODO: validate ticker against the known universe
    # TODO: select ... from MART_TABLE where ticker = %(ticker)s order by filed_date desc limit %(periods)s
    raise NotImplementedError
