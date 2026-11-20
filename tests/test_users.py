"""Tests for app accounts and the stay-signed-in pass (src/agents/users.py).
A temporary users file; no network.

Run from the repo root:  uv run python -m unittest discover tests
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agents import users  # noqa: E402

SECRET = {"APP_SESSION_SECRET": "x" * 40}


class Accounts(unittest.TestCase):
    def setUp(self):
        self.file = Path(tempfile.mkdtemp()) / "users.json"

    def test_right_password_only(self):
        users.add("Shareena", "correct horse battery", self.file)
        self.assertEqual(users.check("shareena", "correct horse battery", self.file), "shareena")
        self.assertIsNone(users.check("shareena", "wrong password!!", self.file))
        self.assertIsNone(users.check("nobody", "correct horse battery", self.file))
        self.assertNotIn("correct horse", self.file.read_text())        # only the hash is stored

    def test_rules_for_new_accounts(self):
        with self.assertRaisesRegex(ValueError, "at least 10"):
            users.add("nithya", "short", self.file)
        with self.assertRaisesRegex(ValueError, "Username"):
            users.add("bad name!", "long enough password", self.file)
        self.assertFalse(users.any_users(self.file))

    def test_removed_account_can_no_longer_sign_in(self):
        users.add("anusha", "long enough password", self.file)
        self.assertTrue(users.remove("anusha", self.file))
        self.assertIsNone(users.check("anusha", "long enough password", self.file))


class StaySignedIn(unittest.TestCase):
    def setUp(self):
        self.file = Path(tempfile.mkdtemp()) / "users.json"
        users.add("shareena", "correct horse battery", self.file)
        p = mock.patch.dict(os.environ, SECRET)
        p.start()
        self.addCleanup(p.stop)

    def test_a_pass_works_until_it_expires(self):
        token = users.make_pass("shareena", now=1_000)
        self.assertEqual(users.read_pass(token, self.file, now=1_000 + 3600), "shareena")
        self.assertIsNone(users.read_pass(token, self.file, now=1_000 + 13 * 3600))

    def test_a_changed_or_foreign_pass_is_refused(self):
        token = users.make_pass("shareena")
        name, expiry, sig = token.split(".")
        self.assertIsNone(users.read_pass(f"admin.{expiry}.{sig}", self.file))          # other user
        self.assertIsNone(users.read_pass(f"{name}.{int(expiry) + 99999}.{sig}", self.file))  # longer
        with mock.patch.dict(os.environ, {"APP_SESSION_SECRET": "y" * 40}):
            self.assertIsNone(users.read_pass(token, self.file))                        # other server
        self.assertIsNone(users.read_pass("garbage", self.file))

    def test_removing_the_account_ends_its_passes(self):
        token = users.make_pass("shareena")
        users.remove("shareena", self.file)
        self.assertIsNone(users.read_pass(token, self.file))

    def test_no_pass_without_a_strong_secret(self):
        with mock.patch.dict(os.environ, {"APP_SESSION_SECRET": "short"}):
            self.assertIsNone(users.make_pass("shareena"))
            self.assertIsNone(users.read_pass("shareena.9999999999.abc", self.file))


if __name__ == "__main__":
    unittest.main()
