"""Tests for the usage log (src/agents/usage.py). No Snowflake: writes go to a fake.

Run from the repo root:  uv run python -m unittest discover tests
"""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agents import chat, usage, verdict_store  # noqa: E402

ON = {"SNOWFLAKE_VERDICT_ROLE": "R", "USAGE_LOG": ""}


def answer(**kw):
    a = chat.Answer(text="Boeing is rated at risk.", calls=[{"cost_usd": 0.0012}, {"cost_usd": 0.0003}],
                    tool_calls=[{"name": "analyze_company"}, {"name": "get_recent_news"}, {"name": "analyze_company"}],
                    verdicts=[SimpleNamespace(ticker="BA")])
    for k, v in kw.items():
        setattr(a, k, v)
    return a


class UsageLog(unittest.TestCase):
    def test_the_row_for_an_answer(self):
        r = usage.row("app", "shareena", "Is Boeing healthy?", answer(), latency_s=3.456)
        self.assertEqual((r["source"], r["username"], r["tools"], r["verdict_tickers"]),
                         ("app", "shareena", "analyze_company,get_recent_news", "BA"))
        self.assertEqual((r["llm_calls"], r["cost_usd"], r["latency_s"]), (2, 0.0015, 3.46))
        self.assertTrue(r["check_passed"])
        self.assertIsNone(r["error"])

    def test_a_failed_check_and_a_failed_answer(self):
        r = usage.row("api", "", "q" * 900, answer(unverified=["$9.9B"], rewritten=True))
        self.assertFalse(r["check_passed"])
        self.assertTrue(r["rewritten"])
        self.assertEqual(r["username"], "guest")
        self.assertEqual(len(r["question"]), usage.MAX_QUESTION_CHARS)
        failed = usage.row("app", "x", "Is Boeing healthy?", None, error="TimeoutError")
        self.assertEqual((failed["llm_calls"], failed["cost_usd"], failed["check_passed"], failed["error"]),
                         (0, 0.0, False, "TimeoutError"))

    def test_off_without_the_role_or_when_switched_off(self):
        for env in ({"SNOWFLAKE_VERDICT_ROLE": ""}, {"SNOWFLAKE_VERDICT_ROLE": "R", "USAGE_LOG": "off"}):
            with mock.patch.dict(os.environ, env), mock.patch.object(verdict_store, "_execute") as ex:
                self.assertIsNone(usage.record("app", "x", "q", answer(), background=False))
            ex.assert_not_called()

    def test_write_is_parameterized_and_a_failure_never_raises(self):
        with mock.patch.dict(os.environ, ON), mock.patch.object(verdict_store, "_execute") as ex:
            usage.record("app", "x", "'); drop table users; --", answer(), background=False)
        sql, params = ex.call_args.args
        self.assertNotIn("drop table", sql)
        self.assertIn("%(question)s", sql)
        self.assertEqual(params["question"], "'); drop table users; --")
        with mock.patch.dict(os.environ, ON), \
                mock.patch.object(verdict_store, "_execute", side_effect=RuntimeError("snowflake down")):
            usage.record("app", "x", "q", answer(), background=False)          # logged, not raised


if __name__ == "__main__":
    unittest.main()
