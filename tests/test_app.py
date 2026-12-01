"""Tests for the app's limits (src/agents/guard.py) and the chat page
(src/view/chat_app.py, through Streamlit's AppTest). The page only talks to
the API (src/view/api_client.py), so the API is replaced by a fake here.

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

from agents import guard  # noqa: E402
from test_agents import ScriptedLLM, run, verdict  # noqa: E402
from view import api_client as api  # noqa: E402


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


class FakeApi:
    """Stands in for the FastAPI backend: the functions of view.api_client."""

    def __init__(self):
        self.asked, self.users = [], {"shareena": True, "nithya": False}   # name -> admin
        self.can_ask, self.voice, self.answer_cards = True, False, ["watch"]

    def sign_in(self, username, password):
        if username in self.users and password == "correct horse battery":
            return f"tok-{username}"
        raise api.ApiError(401, "That username or password isn't right.")

    def me(self, token):
        name = token.removeprefix("tok-")
        if name not in self.users:
            raise api.ApiError(401, "Sign in first.")
        return {"username": name, "admin": self.users[name], "can_ask": self.can_ask, "voice": self.voice}

    def companies(self, token):
        return [{"ticker": "BA", "name": "Boeing", "sector": "Industrials"},
                {"ticker": "AAPL", "name": "Apple", "sector": "Information Technology"}]

    def prices(self, token, ticker, days=365):
        return [{"trade_date": "2026-11-01", "adj_close_price": 200.0},
                {"trade_date": "2026-11-02", "adj_close_price": 201.0}]

    def saved_verdict(self, token, ticker):
        v, _ = run(ScriptedLLM([verdict("at_risk")] * 5))
        return {"made_at": "2026-11-20T10:00", "current": False, "verdict": v.model_dump(),
                "rating_history": [{"rating": "at_risk", "since": "2026-11-11"}]}

    def ask(self, token, question, conversation_id):
        self.asked.append((question, conversation_id))
        cards = []
        for rating, company in zip(self.answer_cards, ("Boeing", "Intel", "Apple")):
            v, _ = run(ScriptedLLM([verdict(rating)] * 5))
            v.company = company
            cards.append(v.model_dump())
        return {"conversation_id": "c1", "answer": "Boeing is rated watch ($24.2B revenue).", "verdicts": cards,
                "unverified": [], "tools_used": ["analyze_company"], "cost_usd": 0.004,
                "rating_history": {"BA": [{"rating": "watch", "since": "2026-11-11"}]}}

    def transcribe(self, token, wav):
        return "is Boeing healthy"

    def list_users(self, token):
        return [{"username": n, "added": "2026-11-20", "admin": a} for n, a in self.users.items()]

    def add_user(self, token, username, password):
        self.users[username] = False
        return {"username": username, "password": None if password else "generated-pass-123"}

    def remove_user(self, token, username):
        self.users.pop(username)


class ChatPage(unittest.TestCase):
    def setUp(self):
        from streamlit.testing.v1 import AppTest

        self.fake = FakeApi()
        for name in ("sign_in", "me", "companies", "prices", "saved_verdict", "ask", "transcribe",
                     "list_users", "add_user", "remove_user"):
            p = mock.patch.object(api, name, getattr(self.fake, name))
            p.start()
            self.addCleanup(p.stop)
        self.at = AppTest.from_file(str(SRC / "view" / "chat_app.py"), default_timeout=30)

    def sign_in(self, name="shareena", password="correct horse battery"):
        self.at.run()
        self.at.text_input[0].input(name)
        self.at.text_input[1].input(password)
        self.at.button[0].click().run()

    def test_wrong_password_keeps_the_chat_closed(self):
        self.sign_in(password="wrong password!!")
        self.assertEqual(len(self.at.chat_input), 0)
        self.assertIn("isn't right", self.at.error[0].value)

    def test_question_goes_to_the_api_and_shows_the_card(self):
        self.sign_in()
        self.assertFalse(self.at.exception)
        self.at.chat_input[0].set_value("Is Boeing healthy?").run()
        self.assertEqual(self.fake.asked, [("Is Boeing healthy?", None)])
        text = " ".join(m.value for m in self.at.markdown)
        self.assertIn("rated watch", text)
        self.assertIn("WATCH", text)                                    # the card
        self.assertIn("Rated WATCH since Nov 11", " ".join(c.value for c in self.at.caption))
        self.assertNotIn("Is Boeing financially healthy?", [b.label for b in self.at.button])  # examples gone
        self.at.chat_input[0].set_value("And its debt?").run()
        self.assertEqual(self.fake.asked[-1], ("And its debt?", "c1"))   # same conversation

    def test_many_cards_are_collapsed_riskiest_first(self):
        self.fake.answer_cards = ["healthy", "at_risk", "watch"]
        self.sign_in()
        self.at.chat_input[0].set_value("Which companies are risky?").run()
        self.assertFalse(self.at.exception)
        titles = [e.label for e in self.at.expander if "badge" in e.label]
        self.assertEqual(len(titles), 3)
        self.assertIn("Intel", titles[0])                               # at_risk first

    def test_saved_card_from_the_sidebar(self):
        self.sign_in()
        next(b for b in self.at.button if b.label == "Show card").click().run()
        self.assertFalse(self.at.exception)
        self.assertIn("AT RISK", " ".join(m.value for m in self.at.markdown))

    def test_card_lists_the_news_it_read_even_when_uncited(self):
        self.sign_in()
        next(b for b in self.at.button if b.label == "Show card").click().run()
        self.assertFalse(self.at.exception)
        news = [e for e in self.at.expander if e.label.startswith("News considered")]
        self.assertEqual(len(news), 1)
        self.assertIn("cnbc.com: Boeing jet deliveries drop 14% in October",
                      " ".join(m.value for m in news[0].markdown))

    def test_mic_only_when_the_api_has_voice(self):
        self.sign_in()
        self.assertFalse(self.at.chat_input[0].proto.accept_audio)
        self.fake.voice = True
        self.at.run()
        self.assertTrue(self.at.chat_input[0].proto.accept_audio)

    def test_transcript_lands_in_the_chat_box_and_is_not_sent(self):
        self.fake.voice = True
        self.sign_in()
        self.at.session_state["prefill"] = "is Boeing healthy"
        self.at.run()
        self.assertEqual(self.at.chat_input[0].proto.value, "is Boeing healthy")
        self.assertEqual(self.fake.asked, [])                            # waits for Enter

    def test_a_reload_keeps_you_signed_in_and_sign_out_ends_it(self):
        self.sign_in()
        token = self.at.query_params["s"]
        token = token[0] if isinstance(token, list) else token
        from streamlit.testing.v1 import AppTest
        again = AppTest.from_file(str(SRC / "view" / "chat_app.py"), default_timeout=30)
        again.query_params["s"] = token
        again.run()
        self.assertEqual(len(again.chat_input), 1)
        next(b for b in again.button if b.label == "Sign out").click().run()
        self.assertEqual(len(again.chat_input), 0)

    def test_only_admins_see_manage_users_and_can_add_one(self):
        self.sign_in("nithya")
        self.assertNotIn("Manage users", [b.label for b in self.at.button])
        self.at = type(self.at).from_file(str(SRC / "view" / "chat_app.py"), default_timeout=30)
        self.sign_in("shareena")
        next(b for b in self.at.button if b.label == "Manage users").click().run()
        next(t for t in self.at.text_input if t.label == "Username").input("anusha")
        next(b for b in self.at.button if b.label == "Add user").click().run()
        self.assertFalse(self.at.exception)
        self.assertIn("anusha", self.fake.users)
        self.assertEqual(self.at.code[0].value, "generated-pass-123")   # shown once

    def test_past_the_daily_cap_no_questions_are_sent(self):
        self.fake.can_ask = False
        self.sign_in()
        self.assertTrue(self.at.chat_input[0].disabled)
        self.assertIn("budget is used up", self.at.info[0].value)

    def test_service_down_shows_a_plain_message(self):
        self.sign_in()
        token = self.at.session_state["token"]
        with mock.patch.object(api, "me", side_effect=api.ApiError(0, "The FinPulseAI service isn't reachable right now.")):
            self.at.run()
        self.assertIn("isn't reachable", self.at.error[0].value)
        self.assertEqual(self.at.session_state["token"], token)            # still signed in afterwards


if __name__ == "__main__":
    unittest.main()
