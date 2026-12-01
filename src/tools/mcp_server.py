"""MCP server exposing the read-only warehouse tools (src/tools/warehouse.py).

Run from the repo root (stdio transport, which is what MCP clients launch):
    uv run python src/tools/mcp_server.py

Reads Snowflake settings from .env. Variables already set in the environment
win, as with python-dotenv everywhere else in the project.
"""
import functools
import json
import sys
from pathlib import Path

from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))
from tools import warehouse  # noqa: E402

load_dotenv(REPO_ROOT / ".env")

READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

server = MCPServer(
    name="finpulseai-warehouse",
    instructions=(
        "Read-only access to FinPulseAI's Snowflake warehouse: SEC filing "
        "financials, daily prices, and searchable 10-K risk-factor passages for "
        "a set of US companies. Call list_companies first. Every figure and passage "
        "comes with the filing it came from (accession_no, filing_url): cite it. "
        "Missing values are null, meaning unknown, not zero."
    ),
)


def _expose(fn):
    # ToolInputError is the caller's mistake (bad ticker, out-of-range number):
    # re-raise as ToolError so the message reaches the model and it can fix the
    # call. Anything else stays a generic error whose details stay server-side.
    #
    # The result is always ONE JSON document: MCP splits a returned list into
    # one content block per item, which hands the model a fragmented answer.
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            result = fn(*args, **kwargs)
        except warehouse.ToolInputError as exc:
            raise ToolError(str(exc)) from exc
        if isinstance(result, list):
            result = {"count": len(result), "rows": result}
        return json.dumps(result, default=str)

    server.add_tool(wrapper, annotations=READ_ONLY, structured_output=False)


for _fn in warehouse.TOOLS.values():
    _expose(_fn)


if __name__ == "__main__":
    server.run("stdio")
