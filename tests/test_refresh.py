"""Tests for remaking verdict cards on new filings (src/agents/refresh.py)
and the rating history (verdict_store.history / changes). No Snowflake, no LLM.

Run from the repo root:  uv run python -m unittest discover tests
"""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agents import refresh, verdict_store  # noqa: E402


def key(ticker, accession):
    return verdict_store.Key(ticker, accession, "ANALYTICS_MARTS", "claude-haiku-5-5", "abc")


class Refresh(unittest.TestCase):
    def setUp(self):
        self.latest = {"BA": "0001-26-000099", "DIS": "0002-26-000050", "W": "0003-26-000010"}
        self.saved = {"BA": [{"accession_no": "0001-26-000050", "rating": "watch"}],    # new 10-Q since
                      "DIS": [{"accession_no": "0002-26-000050", "rating": "watch"}],   # up to date
                      "W": []}                                                         # never made
        patches = [mock.patch.dict(os.environ, {"SNOWFLAKE_VERDICT_ROLE": "R"}),
                   mock.patch.object(verdict_store, "key_for", lambda t: key(t, self.latest[t])),
                   mock.patch.object(verdict_store, "history", lambda t, m, limit=20: self.saved[t])]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.ran = []

    def run_card(self, rating="at_risk", cost=0.02):
        def run(ticker):
            self.ran.append(ticker)
            return SimpleNamespace(rating=rating), cost, False
        return run

    def test_only_companies_with_a_new_filing_get_a_new_card(self):
        out = refresh.refresh(["BA", "DIS", "W"], budget=1.0, run=self.run_card())
        self.assertEqual(self.ran, ["BA", "W"])
        self.assertEqual(out["DIS"], "unchanged: no new filing")
        self.assertIn("was watch", out["BA"])                     # a rating change is reported

    def test_the_budget_postpones_the_rest(self):
        out = refresh.refresh(["BA", "W"], budget=0.04, run=self.run_card())
        self.assertEqual(self.ran, ["BA"])
        self.assertTrue(out["W"].startswith("postponed"))

    def test_one_failure_does_not_stop_the_others(self):
        def run(ticker):
            if ticker == "BA":
                raise RuntimeError("verification failed")
            return SimpleNamespace(rating="watch"), 0.02, False
        out = refresh.refresh(["BA", "W"], budget=1.0, run=run)
        self.assertEqual(out["BA"], "failed: RuntimeError")
        self.assertTrue(out["W"].startswith("new card"))

    def test_nothing_without_the_verdict_store(self):
        with mock.patch.dict(os.environ, {"SNOWFLAKE_VERDICT_ROLE": ""}):
            out = refresh.refresh(["BA"], run=self.run_card())
        self.assertEqual(self.ran, [])
        self.assertTrue(out["BA"].startswith("skipped"))


class RatingHistory(unittest.TestCase):
    def test_reduced_to_changes_oldest_first(self):
        newest_first = [{"created_at": "2026-11-20 10:00", "rating": "healthy"},
                        {"created_at": "2026-11-19 10:00", "rating": "watch"},
                        {"created_at": "2026-11-11 10:00", "rating": "watch"}]
        self.assertEqual(verdict_store.changes(newest_first),
                         [{"rating": "watch", "since": "2026-11-11"},
                          {"rating": "healthy", "since": "2026-11-20"}])

    def test_the_card_line(self):
        from view.cards import history_line
        self.assertEqual(history_line([{"rating": "at_risk", "since": "2026-11-11"}]), "Rated AT RISK since Nov 11")
        self.assertEqual(history_line([{"rating": "watch", "since": "2026-11-11"},
                                       {"rating": "healthy", "since": "2026-11-20"}]),
                         "Rating history: WATCH (Nov 11) → HEALTHY (Nov 20)")
        self.assertEqual(history_line([]), "")

    def test_history_query_is_parameterized(self):
        with mock.patch.object(verdict_store, "_fetch", return_value=[]) as fetch:
            verdict_store.history("ba", "ANALYTICS_MARTS", limit=5)
        sql, params = fetch.call_args.args
        self.assertNotIn("BA", sql)
        self.assertEqual(params, {"ticker": "BA", "marts_schema": "ANALYTICS_MARTS", "limit": 5})


if __name__ == "__main__":
    unittest.main()
