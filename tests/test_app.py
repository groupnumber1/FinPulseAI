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

from agents import chat, guard, users, verdict_store  # noqa: E402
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
        self.assertEqual(short_value("debt_to_equity", None), "n/a")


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
            mock.patch.dict(os.environ, {"APP_ACCESS_CODE": "fin-2026", "SNOWFLAKE_VERDICT_ROLE": "",
                                         "GRADIUM_API_KEY": "", "APP_SESSION_SECRET": "s" * 40}),
            mock.patch.object(users, "USERS_FILE", self.dir / "users.json"),   # no accounts: the code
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

    def test_mic_is_in_the_chat_box_only_when_gradium_is_set_up(self):
        self.enter()
        self.assertFalse(self.at.chat_input[0].proto.accept_audio)
        with mock.patch.dict(os.environ, {"GRADIUM_API_KEY": "test-key"}):
            self.at.run()
            self.assertTrue(self.at.chat_input[0].proto.accept_audio)

    def test_transcript_lands_in_the_chat_box_and_is_not_sent(self):
        with mock.patch.dict(os.environ, {"GRADIUM_API_KEY": "test-key"}):
            self.enter()
            self.at.session_state["prefill"] = "is Boeing healthy"        # what the mic heard
            self.at.run()
            self.assertFalse(self.at.exception)
            self.assertEqual(self.at.chat_input[0].proto.value, "is Boeing healthy")
            self.assertEqual(FakeSession.asked, [])                       # waits for Enter
            self.at.chat_input[0].set_value("Is Boeing healthy?").run()   # edited, then sent
        self.assertEqual(FakeSession.asked, ["Is Boeing healthy?"])

    def test_many_cards_are_collapsed_riskiest_first(self):
        def many(self, question):
            FakeSession.asked.append(question)
            cards = []
            for rating, company in (("healthy", "Apple"), ("at_risk", "Boeing"), ("watch", "Intel")):
                v, _ = run(ScriptedLLM([verdict(rating)] * 5))
                v.company = company
                cards.append(v)
            return chat.Answer(text="Boeing is the only one at risk.", verdicts=cards, calls=[],
                               tool_calls=[{"name": "analyze_company", "input": {}}])
        with mock.patch.object(FakeSession, "ask", many):
            self.enter()
            self.at.chat_input[0].set_value("Which companies are risky?").run()
        self.assertFalse(self.at.exception)
        titles = [e.label for e in self.at.expander if "badge" in e.label]
        self.assertEqual(len(titles), 3)
        self.assertIn("Boeing", titles[0])                       # riskiest first

    def test_accounts_sign_in_and_stay_signed_in_after_a_reload(self):
        users.add("shareena", "correct horse battery")
        self.at.run()
        self.at.text_input[0].input("shareena")
        self.at.text_input[1].input("wrong password!!")
        self.at.button[0].click().run()
        self.assertIn("isn't right", self.at.error[0].value)
        self.at.text_input[1].input("correct horse battery")
        self.at.button[0].click().run()
        self.assertEqual(len(self.at.chat_input), 1)
        token = self.at.query_params["s"]
        token = token[0] if isinstance(token, list) else token

        from streamlit.testing.v1 import AppTest                        # a reload = a new session
        again = AppTest.from_file(str(SRC / "view" / "chat_app.py"), default_timeout=30)
        again.query_params["s"] = token
        again.run()
        self.assertEqual(len(again.chat_input), 1)
        next(b for b in again.button if b.label == "Sign out").click().run()
        self.assertEqual(len(again.chat_input), 0)                      # back to the sign-in page

    def sign_in(self, name, password):
        self.at.run()
        self.at.text_input[0].input(name)
        self.at.text_input[1].input(password)
        self.at.button[0].click().run()

    def test_only_admins_see_manage_users(self):
        users.add("shareena", "correct horse battery")
        users.add("nithya", "another long password")
        with mock.patch.dict(os.environ, {"APP_ADMINS": "shareena"}):
            self.sign_in("nithya", "another long password")
            self.assertNotIn("Manage users", [b.label for b in self.at.button])
            self.assertFalse(users.is_admin("nithya"))
            self.assertTrue(users.is_admin("shareena"))

    def test_admin_adds_a_user_with_a_generated_password(self):
        users.add("shareena", "correct horse battery")
        with mock.patch.dict(os.environ, {"APP_ADMINS": "shareena"}):
            self.sign_in("shareena", "correct horse battery")
            next(b for b in self.at.button if b.label == "Manage users").click().run()
            self.assertFalse(self.at.exception)
            next(t for t in self.at.text_input if t.label == "Username").input("anusha")
            next(b for b in self.at.button if b.label == "Add user").click().run()
            self.assertFalse(self.at.exception)
        self.assertIn("anusha", dict(users.list_users()))
        generated = self.at.code[0].value                      # shown once to the admin
        self.assertEqual(users.check("anusha", generated), "anusha")

    def test_past_the_daily_cap_no_questions_are_sent(self):
        guard.DailySpend().add(0.95)
        self.enter()
        self.assertTrue(self.at.chat_input[0].disabled)
        self.assertIn("budget is used up", self.at.info[0].value)


if __name__ == "__main__":
    unittest.main()
