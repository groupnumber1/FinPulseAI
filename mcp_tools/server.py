"""MCP server exposing the three FilingPulse tools.

Run standalone (e.g. for Claude Desktop / MCP inspector):  python -m mcp_tools.server

TODO: confirm the MCP Python SDK API version the team installs; this follows
the FastMCP pattern from the official `mcp` package.
"""
from mcp.server.fastmcp import FastMCP

from mcp_tools import compare_companies, get_company_metrics, get_risk_language_diff

mcp = FastMCP("filingpulse")

mcp.tool()(get_company_metrics)
mcp.tool()(compare_companies)
mcp.tool()(get_risk_language_diff)

if __name__ == "__main__":
    mcp.run()
