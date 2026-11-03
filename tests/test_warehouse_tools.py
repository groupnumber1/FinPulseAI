"""Unit tests for src/tools/warehouse.py. No Snowflake needed: the query layer
is mocked, so these check validation and what SQL/params would be sent.

Run from the repo root:  uv run python -m unittest discover tests
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tools import warehouse  # noqa: E402
from tools.warehouse import ToolInputError  # noqa: E402


class TickerValidation(unittest.TestCase):
    def test_accepts_known_ticker_case_and_whitespace_insensitive(self):
        self.assertEqual(warehouse._ticker(" aapl "), "AAPL")

    def test_rejects_unknown_and_malicious_tickers_before_any_query(self):
        bad = ["ZZZZ", "", "AAPL'; drop table x; --", "AAPL OR 1=1", None, 123, ["AAPL"]]
        with mock.patch.object(warehouse, "_query") as query:
            for value in bad:
                with self.subTest(value=value):
                    with self.assertRaises(ToolInputError):
                        warehouse.get_company_snapshot(value)
            query.assert_not_called()


class NumericBounds(unittest.TestCase):
    def test_quarters_and_days_bounds(self):
        with mock.patch.object(warehouse, "_query", return_value=[]) as query:
            for value in (0, warehouse.MAX_QUARTERS + 1, -5, 2.5, "8", True):
                with self.subTest(quarters=value), self.assertRaises(ToolInputError):
                    warehouse.get_financial_history("AAPL", quarters=value)
            for value in (0, warehouse.MAX_PRICE_DAYS + 1, "90", False):
                with self.subTest(days=value), self.assertRaises(ToolInputError):
                    warehouse.get_price_history("AAPL", days=value)
            query.assert_not_called()


class QueryShape(unittest.TestCase):
    def test_values_are_bound_as_parameters_not_interpolated(self):
        with mock.patch.object(warehouse, "_query", return_value=[]) as query:
            warehouse.get_financial_history("msft", quarters=4)
        sql, params = query.call_args.args
        self.assertEqual(params, {"ticker": "MSFT", "quarters": 4})
        self.assertIn("%(ticker)s", sql)
        self.assertNotIn("MSFT", sql)

    def test_snapshot_requires_exactly_one_row(self):
        with mock.patch.object(warehouse, "_query", return_value=[]):
            with self.assertRaises(RuntimeError):
                warehouse.get_company_snapshot("AAPL")


class ReadOnlyConnection(unittest.TestCase):
    def setUp(self):
        warehouse._conn = None

    def tearDown(self):
        warehouse._conn = None

    def test_app_role_disables_secondary_roles(self):
        fake = mock.MagicMock()
        fake.is_closed.return_value = False
        with mock.patch.dict("os.environ", {"SNOWFLAKE_APP_ROLE": "FINPULSEAI_APP_RO"}), \
                mock.patch.object(warehouse, "get_connection", return_value=fake) as connect:
            warehouse._connection()
        connect.assert_called_once_with(role="FINPULSEAI_APP_RO")
        fake.cursor.return_value.execute.assert_called_once_with("use secondary roles none")

    def test_without_app_role_uses_default_role(self):
        fake = mock.MagicMock()
        env = {k: v for k, v in os.environ.items() if k != "SNOWFLAKE_APP_ROLE"}
        with mock.patch.dict("os.environ", env, clear=True), \
                mock.patch.object(warehouse, "get_connection", return_value=fake) as connect:
            warehouse._connection()
        connect.assert_called_once_with(role=None)
        fake.cursor.return_value.execute.assert_not_called()


class SchemaGuard(unittest.TestCase):
    def test_schema_env_must_be_plain_identifier(self):
        with mock.patch.dict("os.environ", {"SNOWFLAKE_ANALYTICS_SCHEMA": "ANALYTICS_X; drop"}):
            with self.assertRaises(RuntimeError):
                warehouse._marts_schema()
        with mock.patch.dict("os.environ", {"SNOWFLAKE_ANALYTICS_SCHEMA": "analytics_mshareena"}):
            self.assertEqual(warehouse._marts_schema(), "ANALYTICS_MSHAREENA_MARTS")


if __name__ == "__main__":
    unittest.main()
