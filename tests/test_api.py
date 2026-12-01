"""Tests for the backend API (src/api/main.py) with FastAPI's test client. No
LLM, no Snowflake: the chat session, saved verdicts and spend file are fakes.

Run from the repo root:  uv run python -m unittest discover tests
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from agents import chat, guard, users, verdict_store, voice  # noqa: E402
from api import main  # noqa: E402
from test_agents import ScriptedLLM, run, verdict  # noqa: E402


class FakeSession:
    def __init__(self, *a, **kw):
        self.asked = []

    def ask(self, question):
        self.asked.append(question)
        v, _ = run(ScriptedLLM([verdict("watch")] * 5))
        return chat.Answer(text=f"Answer {len(self.asked)}: Boeing is rated watch.", verdicts=[v],
                           calls=[{"cost_usd": 0.002}], tool_calls=[{"name": "analyze_company", "input": {}}])


class Api(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        real = guard.DailySpend
        patches = [
            mock.patch.dict(os.environ, {"APP_SESSION_SECRET": "s" * 40, "SNOWFLAKE_VERDICT_ROLE": "R",
                                         "USAGE_LOG": "off"}),
            mock.patch.object(users, "USERS_FILE", self.dir / "users.json"),
            mock.patch.object(chat, "ChatSession", FakeSession),
            mock.patch.object(guard, "DailySpend", lambda: real(budget_usd=1.0, folder=self.dir)),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        main._login_failures.clear()
        main._conversations.clear()
        users.add("shareena", "correct horse battery")
        self.api = TestClient(main.app)

    def token(self):
        r = self.api.post("/auth/token", json={"username": "shareena", "password": "correct horse battery"})
        self.assertEqual(r.status_code, 200)
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def test_health_is_open_everything_else_needs_a_token(self):
        self.assertEqual(self.api.get("/health").json(), {"status": "ok"})
        for method, path in (("get", "/companies"), ("get", "/verdicts/BA"), ("post", "/chat")):
            self.assertEqual(getattr(self.api, method)(path).status_code, 401, path)
        self.assertEqual(self.api.get("/companies", headers={"Authorization": "Bearer forged.1.x"}).status_code, 401)

    def test_wrong_passwords_are_refused_then_rate_limited(self):
        for _ in range(main.MAX_LOGIN_FAILURES):
            r = self.api.post("/auth/token", json={"username": "shareena", "password": "wrong password!!"})
            self.assertEqual(r.status_code, 401)
        r = self.api.post("/auth/token", json={"username": "shareena", "password": "correct horse battery"})
        self.assertEqual(r.status_code, 429)

    def test_companies_and_a_saved_verdict(self):
        auth = self.token()
        tickers = [c["ticker"] for c in self.api.get("/companies", headers=auth).json()]
        self.assertIn("BA", tickers)
        v, _ = run(ScriptedLLM([verdict("at_risk")] * 5))
        with mock.patch.object(verdict_store, "key_for", return_value="key"), \
                mock.patch.object(verdict_store, "find", return_value={"started_at": "2026-11-20", "verdict": v.model_dump()}), \
                mock.patch.object(verdict_store, "history", return_value=[{"created_at": "2026-11-11", "rating": "at_risk"}]):
            r = self.api.get("/verdicts/ba", headers=auth)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["verdict"]["rating"], "at_risk")
        self.assertTrue(r.json()["current"])
        self.assertEqual(r.json()["rating_history"], [{"rating": "at_risk", "since": "2026-11-11"}])
        self.assertEqual(self.api.get("/verdicts/ZZZZ", headers=auth).status_code, 404)

    def test_chat_follow_up_keeps_the_conversation_and_counts_the_cost(self):
        auth = self.token()
        first = self.api.post("/chat", headers=auth, json={"question": "Is Boeing healthy?"}).json()
        self.assertEqual(first["verdicts"][0]["rating"], "watch")
        self.assertEqual(first["tools_used"], ["analyze_company"])
        again = self.api.post("/chat", headers=auth, json={"question": "And its debt?",
                                                           "conversation_id": first["conversation_id"]}).json()
        self.assertTrue(again["answer"].startswith("Answer 2"))              # same session remembered
        self.assertAlmostEqual(guard.DailySpend().spent(), 0.004)

    def test_chat_stops_at_the_daily_cap(self):
        auth = self.token()
        guard.DailySpend().add(0.95)
        r = self.api.post("/chat", headers=auth, json={"question": "Is Boeing healthy?"})
        self.assertEqual(r.status_code, 429)

    def test_errors_hide_internal_details(self):
        auth = self.token()
        with mock.patch.object(FakeSession, "ask", side_effect=RuntimeError("password=hunter2 at db.internal")):
            r = TestClient(main.app, raise_server_exceptions=False).post(
                "/chat", headers=auth, json={"question": "Is Boeing healthy?"})
        self.assertEqual(r.status_code, 500)
        self.assertNotIn("hunter2", r.text)

    def test_me_prices_and_the_source_header(self):
        auth = self.token()
        with mock.patch.dict(os.environ, {"APP_ADMINS": "shareena", "GRADIUM_API_KEY": ""}):
            me = self.api.get("/me", headers=auth).json()
        self.assertEqual(me, {"username": "shareena", "admin": True, "can_ask": True, "voice": False})
        from tools import warehouse
        rows = [{"trade_date": "2026-11-02", "adj_close_price": 201.0}]
        with mock.patch.object(warehouse, "get_price_history", return_value=rows) as prices:
            self.assertEqual(self.api.get("/prices/ba?days=30", headers=auth).json(), rows)
        prices.assert_called_once_with("BA", 30)
        self.assertEqual(self.api.get("/prices/ZZZZ", headers=auth).status_code, 404)
        with mock.patch("agents.usage.record") as record:
            self.api.post("/chat", headers={**auth, "X-Client": "app"}, json={"question": "Is Boeing healthy?"})
        self.assertEqual(record.call_args.args[0], "app")             # logged as the app, not the API

    def test_transcribe(self):
        auth = self.token()
        with mock.patch.dict(os.environ, {"GRADIUM_API_KEY": ""}):
            self.assertEqual(self.api.post("/transcribe", headers=auth, content=b"wav").status_code, 503)
        with mock.patch.dict(os.environ, {"GRADIUM_API_KEY": "k"}), \
                mock.patch.object(voice, "transcribe", return_value="is Boeing healthy") as tx:
            r = self.api.post("/transcribe", headers={**auth, "Content-Type": "audio/wav"}, content=b"RIFFwav")
        self.assertEqual(r.json(), {"text": "is Boeing healthy"})
        tx.assert_called_once_with(b"RIFFwav")
        with mock.patch.dict(os.environ, {"GRADIUM_API_KEY": "k"}), \
                mock.patch.object(voice, "transcribe", side_effect=voice.VoiceError("Please keep the recording under 60 seconds.")):
            r = self.api.post("/transcribe", headers=auth, content=b"x")
        self.assertEqual((r.status_code, r.json()["detail"]), (422, "Please keep the recording under 60 seconds."))

    def test_admin_routes_are_for_admins_only(self):
        users.add("nithya", "another long password")
        auth = self.token()
        r = self.api.post("/auth/token", json={"username": "nithya", "password": "another long password"})
        theirs = {"Authorization": f"Bearer {r.json()['access_token']}"}
        with mock.patch.dict(os.environ, {"APP_ADMINS": "shareena"}):
            self.assertEqual(self.api.get("/admin/users", headers=theirs).status_code, 403)
            made = self.api.post("/admin/users", headers=auth, json={"username": "anusha"}).json()
            self.assertEqual(users.check("anusha", made["password"]), "anusha")   # generated, shown once
            names = [u["username"] for u in self.api.get("/admin/users", headers=auth).json()]
            self.assertEqual(sorted(names), ["anusha", "nithya", "shareena"])
            self.assertEqual(self.api.delete("/admin/users/shareena", headers=auth).status_code, 422)  # not yourself
            self.assertEqual(self.api.delete("/admin/users/nithya", headers=auth).status_code, 204)
        self.assertEqual(self.api.get("/companies", headers=theirs).status_code, 401)   # their token ends


if __name__ == "__main__":
    unittest.main()
