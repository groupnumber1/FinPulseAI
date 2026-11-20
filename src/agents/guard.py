"""Limits for the shared app: an access code, and a daily cap on LLM spend.

The cap is for the whole app, not one visitor: every answer's cost is added
to today's total (UTC) in data/spend/<date>.json. Past the cap, no new LLM
calls are made; saved verdict cards are still shown. One app process on one
server (the EC2 plan), so a file and a lock are enough. The Anthropic console
spend limit stays the hard backstop.
"""
import hmac
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

from extract.config import DATA_DIR

SPEND_DIR = DATA_DIR / "spend"
DAILY_BUDGET_USD = float(os.getenv("APP_DAILY_BUDGET_USD") or "1.00")
# What one question may cost at most: the chat's cap plus one new verdict run.
QUESTION_RESERVE_USD = 0.05 + 0.25
MAX_CODE_ATTEMPTS = 5

_lock = threading.Lock()


def access_code_ok(entered: str) -> bool:
    """Fails closed: with no APP_ACCESS_CODE set, nobody gets in."""
    expected = os.getenv("APP_ACCESS_CODE") or ""
    return bool(expected) and hmac.compare_digest(entered.strip().encode(), expected.encode())


def access_code_set() -> bool:
    return bool(os.getenv("APP_ACCESS_CODE"))


class DailySpend:
    def __init__(self, budget_usd: float = DAILY_BUDGET_USD, folder: Path = SPEND_DIR, today=None):
        self.budget_usd = budget_usd
        self.folder = folder
        self._today = today or (lambda: datetime.now(timezone.utc).date().isoformat())

    def _path(self) -> Path:
        return self.folder / f"{self._today()}.json"

    def _read(self) -> dict:
        try:
            return json.loads(self._path().read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            return {"spent_usd": 0.0, "questions": 0}

    def spent(self) -> float:
        with _lock:
            return self._read()["spent_usd"]

    def remaining(self) -> float:
        return max(0.0, self.budget_usd - self.spent())

    def can_ask(self) -> bool:
        """Room for one more question at its worst-case cost."""
        return self.remaining() >= QUESTION_RESERVE_USD

    def add(self, usd: float) -> None:
        with _lock:
            data = self._read()
            data["spent_usd"] = round(data["spent_usd"] + usd, 6)
            data["questions"] += 1
            self.folder.mkdir(parents=True, exist_ok=True)
            tmp = self._path().with_suffix(".tmp")
            tmp.write_text(json.dumps(data))
            tmp.replace(self._path())     # atomic: a crash can't leave half a file
