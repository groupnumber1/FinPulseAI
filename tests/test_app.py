"""Tests for the app's limits (src/agents/guard.py) and the chat page
(src/view/chat_app.py, through Streamlit's AppTest). No LLM, key or
warehouse: the chat session and the price tool are fakes.

Run from the repo root:  uv run python -m unittest discover tests
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from agents import chat, guard, verdict_store  # noqa: E402
from test_agents import ScriptedLLM, run, verdict  # noqa: E402
from tools import warehouse  # noqa: E402


class DailySpendCap(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.day = "2026-11-18"
        self.spend = guard.DailySpend(budget_usd=1.0, folder=self.dir, today=lambda: self.day)

    def test_adds_up_and_stops_before_the_cap(self):
        self.assertTrue(self.spend.can_ask())
        self.spend.add(0.60)
        self.spend.add(0.05)
        self.assertAlmostEqual(self.spend.spent(), 0.65)
        self.assertTrue(self.spend.can_ask())      # $0.35 left covers a worst-case $0.30 question
        self.spend.add(0.10)
        self.assertFalse(self.spend.can_ask())     # $0.25 left doesn't

    def test_resets_each_day_and_survives_a_restart(self):
        self.spend.add(0.9)
        again = guard.DailySpend(budget_usd=1.0, folder=self.dir, today=lambda: self.day)
        self.assertAlmostEqual(again.spent(), 0.9)  # same day, new process
        self.day = "2026-11-19"
        self.assertEqual(self.spend.spent(), 0.0)


class CardNumbers(unittest.TestCase):
    def test_money_fits_a_third_of_the_card(self):
        from view.cards import short_value
        self.assertEqual([short_value("net_income", v) for v in (-116e6, 24.19e9, 9.5e9, 114.48e9)],
                         ["-$116M", "$24.2B", "$9.50B", "$114B"])
        self.assertEqual(short_value("net_margin", -0.0048), "-0.48%")
        self.assertEqual(short_value("cash", None), "not reported")


class AccessCode(unittest.TestCase):
    def test_right_code_only(self):
        with mock.patch.dict(os.environ, {"APP_ACCESS_CODE": "fin-2026"}):
            self.assertTrue(guard.access_code_ok("fin-2026"))
            self.assertTrue(guard.access_code_ok(" fin-2026 "))
            self.assertFalse(guard.access_code_ok("fin-2025"))
            self.assertFalse(guard.access_code_ok(""))

    def test_closed_when_no_code_is_configured(self):
        with mock.patch.dict(os.environ, {"APP_ACCESS_CODE": ""}):
            self.assertFalse(guard.access_code_ok(""))
            self.assertFalse(guard.access_code_set())


class FakeSession:
    """Plays ChatSession: a fixed answer with a verdict card."""
    asked = []

    def __init__(self, *a, **kw):
        pass

    def ask(self, question):
        FakeSession.asked.append(question)
        v, _ = run(ScriptedLLM([verdict("watch")] * 5))
        return chat.Answer(text="Boeing is rated watch ($24.2B revenue).", verdicts=[v],
                           calls=[{"cost_usd": 0.004}], tool_calls=[{"name": "analyze_company", "input": {}}])


class ChatPage(unittest.TestCase):
    def setUp(self):
        from streamlit.testing.v1 import AppTest

        self.dir = Path(tempfile.mkdtemp())
        real = guard.DailySpend
        patches = [
            mock.patch.dict(os.environ, {"APP_ACCESS_CODE": "fin-2026", "SNOWFLAKE_VERDICT_ROLE": ""}),
            mock.patch.object(chat, "ChatSession", FakeSession),
            mock.patch.object(guard, "DailySpend", lambda: real(budget_usd=1.0, folder=self.dir)),
            mock.patch.object(warehouse, "get_price_history",
                              return_value=[{"trade_date": "2026-11-01", "adj_close_price": 200.0},
                                            {"trade_date": "2026-11-02", "adj_close_price": 201.0}]),
            mock.patch.object(verdict_store, "enabled", return_value=False),
            mock.patch("dotenv.load_dotenv"),      # keep the real .env out of the test
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        FakeSession.asked = []
        self.at = AppTest.from_file(str(SRC / "view" / "chat_app.py"), default_timeout=30)

    def enter(self, code="fin-2026"):
        self.at.run()
        self.at.text_input[0].input(code)
        self.at.button[0].click()
        self.at.run()

    def test_wrong_code_keeps_the_chat_closed(self):
        self.enter("nope")
        self.assertEqual(len(self.at.chat_input), 0)
        self.assertIn("isn't right", self.at.error[0].value)

    def test_question_shows_the_answer_card_and_counts_the_cost(self):
        self.enter()
        self.assertFalse(self.at.exception)
        self.at.chat_input[0].set_value("Is Boeing healthy?").run()
        self.assertEqual(FakeSession.asked, ["Is Boeing healthy?"])
        text = " ".join(m.value for m in self.at.markdown)
        self.assertIn("rated watch", text)
        self.assertIn("WATCH", text)                       # the card
        self.assertAlmostEqual(guard.DailySpend().spent(), 0.004)
        labels = [b.label for b in self.at.button]
        self.assertNotIn("Is Boeing financially healthy?", labels)   # examples gone once a question is asked

    def test_past_the_daily_cap_no_questions_are_sent(self):
        guard.DailySpend().add(0.95)
        self.enter()
        self.assertTrue(self.at.chat_input[0].disabled)
        self.assertIn("budget is used up", self.at.info[0].value)


if __name__ == "__main__":
    unittest.main()
