"""Unit tests for src/tools/warehouse.py. No Snowflake needed: the query layer
is mocked, so these check validation and what SQL/params would be sent.

Run from the repo root:  uv run python -m unittest discover tests
"""
import json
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


class RecentNews(unittest.TestCase):
    def test_bounds_and_parameters(self):
        with mock.patch.object(warehouse, "_query", return_value=[]) as query:
            warehouse.get_recent_news("ba", days=3, limit=5)
        sql, params = query.call_args.args
        self.assertEqual(params, {"ticker": "BA", "days": 3, "limit": 5})
        self.assertIn("FCT_COMPANY_NEWS", sql)

    def test_rejects_out_of_range_days(self):
        with mock.patch.object(warehouse, "_query") as query:
            with self.assertRaises(ToolInputError):
                warehouse.get_recent_news("BA", days=365)
        query.assert_not_called()


class SearchRiskFactors(unittest.TestCase):
    def _search(self, **kwargs):
        args = {"ticker": "CCL", "query": "fuel price risk", **kwargs}
        with mock.patch("extract.risk_passages.embed_query", return_value=[0.1] * 384) as embed, \
                mock.patch.object(warehouse, "_query", return_value=[]) as query:
            warehouse.search_risk_factors(**args)
        return embed, query

    def test_query_vector_and_text_are_bound_not_interpolated(self):
        embed, query = self._search(query="fuel price risk'; drop table x; --")
        sql, params = query.call_args.args
        self.assertNotIn("drop table", sql)
        self.assertNotIn("0.1", sql)
        self.assertIn("%(query_vector)s", sql)
        self.assertEqual(len(json.loads(params["query_vector"])), 384)
        embed.assert_called_once_with("fuel price risk'; drop table x; --")

    def test_filters_to_the_embedding_model_and_defaults_to_latest_10k(self):
        _, query = self._search()
        sql, params = query.call_args.args
        self.assertEqual(params["model"], "BAAI/bge-small-en-v1.5")
        self.assertIsNone(params["fiscal_year"])
        self.assertIn("coalesce(%(fiscal_year)s", sql)

    def test_rejects_bad_inputs_before_embedding_or_querying(self):
        bad = [{"query": ""}, {"query": "ab"}, {"query": "x" * 501}, {"query": None},
               {"k": 0}, {"k": 11}, {"fiscal_year": 1999}, {"fiscal_year": "2025"},
               {"ticker": "ZZZZ"}]
        for kwargs in bad:
            with self.subTest(**{k: str(v)[:20] for k, v in kwargs.items()}):
                with mock.patch("extract.risk_passages.embed_query") as embed, \
                        mock.patch.object(warehouse, "_query") as query:
                    with self.assertRaises(ToolInputError):
                        warehouse.search_risk_factors(**{"ticker": "CCL", "query": "fuel risk", **kwargs})
                    embed.assert_not_called()
                    query.assert_not_called()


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


class ReadOnlyConnection(unittest.TestCase):
    def setUp(self):
        warehouse._conn = None
        self.addCleanup(setattr, warehouse, "_conn", None)

    def test_refuses_without_the_app_role(self):
        with mock.patch.dict(os.environ, {"SNOWFLAKE_APP_ROLE": ""}), \
                mock.patch.object(warehouse, "get_connection") as connect:
            with self.assertRaises(RuntimeError):
                warehouse._connection()
        connect.assert_not_called()

    def test_not_cached_when_disabling_secondary_roles_fails(self):
        conn = mock.Mock()
        conn.cursor.return_value.execute.side_effect = RuntimeError("network blip")
        with mock.patch.dict(os.environ, {"SNOWFLAKE_APP_ROLE": "FINPULSEAI_APP_RO"}), \
                mock.patch.object(warehouse, "get_connection", return_value=conn):
            with self.assertRaises(RuntimeError):
                warehouse._connection()
        self.assertIsNone(warehouse._conn)
        conn.close.assert_called_once()


class ExpiredSession(unittest.TestCase):
    def _connection(self, fail_with=None):
        cur = mock.Mock(description=[("TICKER",)])
        cur.fetchall.return_value = [("AAPL",)]
        if fail_with:
            cur.execute.side_effect = fail_with
        return mock.Mock(cursor=mock.Mock(return_value=cur))

    def test_reconnects_once_when_snowflake_session_expired(self):
        expired = Exception("Authentication token has expired.")
        expired.errno = 390114
        stale, fresh = self._connection(expired), self._connection()
        with mock.patch.object(warehouse, "_connection", side_effect=[stale, fresh]), \
                mock.patch.object(warehouse, "_reset_connection") as reset:
            self.assertEqual(warehouse._query("select 1", {}), [{"ticker": "AAPL"}])
        reset.assert_called_once()

    def test_the_saved_verdict_store_reconnects_too(self):
        from agents import verdict_store
        for code in (390112, 390114):
            expired = Exception("Your session has expired.")
            expired.errno = code
            stale, fresh = self._connection(expired), self._connection()
            with mock.patch.object(verdict_store, "_connection", side_effect=[stale, fresh]), \
                    mock.patch.object(verdict_store, "_reset_connection") as reset:
                self.assertEqual(verdict_store._fetch("select 1", {}), [("AAPL",)])
            reset.assert_called_once()

    def test_other_errors_are_not_retried(self):
        broken = self._connection(RuntimeError("syntax error"))
        with mock.patch.object(warehouse, "_connection", return_value=broken), \
                mock.patch.object(warehouse, "_reset_connection") as reset:
            with self.assertRaises(RuntimeError):
                warehouse._query("select 1", {})
        reset.assert_not_called()


if __name__ == "__main__":
    unittest.main()
