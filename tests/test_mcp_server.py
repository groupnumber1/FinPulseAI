"""Tests for src/tools/mcp_server.py through a real MCP client (in memory).
Snowflake is mocked, so no credentials are needed.

Run from the repo root:  uv run python -m unittest discover tests
"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mcp import Client  # noqa: E402

from tools import mcp_server, warehouse  # noqa: E402


async def _call(name: str, arguments: dict):
    # The client must be entered and exited in the same task (anyio cancel
    # scopes), so each test opens its own instead of using setUp/tearDown.
    async with Client(mcp_server.server) as client:
        return await client.call_tool(name, arguments)


class McpServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_lists_exactly_the_warehouse_tools_all_read_only(self):
        async with Client(mcp_server.server) as client:
            tools = (await client.list_tools()).tools
        self.assertEqual({t.name for t in tools}, set(warehouse.TOOLS))
        for tool in tools:
            with self.subTest(tool=tool.name):
                self.assertTrue(tool.annotations.read_only_hint)
                self.assertFalse(tool.annotations.destructive_hint)

    async def test_bad_input_returns_a_correctable_error_to_the_model(self):
        result = await _call("get_company_snapshot", {"ticker": "ZZZZ"})
        self.assertTrue(result.is_error)
        self.assertIn("Unknown ticker", result.content[0].text)
        self.assertIn("AAPL", result.content[0].text)

    async def test_internal_errors_do_not_leak_details(self):
        with mock.patch.object(warehouse, "_query", side_effect=RuntimeError("secret detail")):
            result = await _call("list_companies", {})
        self.assertTrue(result.is_error)
        self.assertNotIn("secret detail", result.content[0].text)

    async def test_success_returns_json(self):
        row = {"ticker": "AAPL", "revenue": 1.0}
        with mock.patch.object(warehouse, "_query", return_value=[row]):
            result = await _call("get_company_snapshot", {"ticker": "aapl"})
        self.assertFalse(result.is_error)
        self.assertEqual(json.loads(result.content[0].text), row)

    async def test_list_results_arrive_as_one_json_document(self):
        rows = [{"ticker": "AAPL"}, {"ticker": "MSFT"}, {"ticker": "V"}]
        with mock.patch.object(warehouse, "_query", return_value=rows):
            result = await _call("list_companies", {})
        self.assertFalse(result.is_error)
        self.assertEqual(len(result.content), 1)
        self.assertEqual(json.loads(result.content[0].text), {"count": 3, "rows": rows})


if __name__ == "__main__":
    unittest.main()
