"""Run records: everything one pipeline run produced, saved as JSON under
data/runs/ so a run can be audited (tokens, cost, latency per LLM call,
prompt versions) and replayed in the Streamlit verdict lab for free."""
import json
from datetime import datetime, timezone
from pathlib import Path

from agents import prompts
from extract.config import DATA_DIR

RUNS_DIR = DATA_DIR / "runs"


class Run:
    """Collects the updates streamed by agents.graph.stream(). Pass the run's
    Spend: its records include calls whose step failed afterwards (a Judge
    sample that errors loses its siblings' updates), so cost is never
    under-reported."""

    def __init__(self, ticker: str, spend=None):
        self.ticker = ticker.upper()
        self.started = datetime.now(timezone.utc)
        self.spend = spend
        self.state: dict = {}
        self._calls: list[dict] = []
        self.revisions: list[list[str]] = []   # the problems sent back each time
        self.error: str | None = None

    def add(self, node: str, update: dict) -> None:
        self._calls += update.get("calls", [])
        if node in ("judge", "revise") and update.get("errors"):
            self.revisions.append(update["errors"])
        self.state.update({k: v for k, v in update.items() if k != "calls"})

    @property
    def calls(self) -> list[dict]:
        return list(self.spend.records) if self.spend is not None else self._calls

    @property
    def cost_usd(self) -> float:
        return sum(c.get("cost_usd", 0) for c in self.calls)

    def to_dict(self) -> dict:
        def dump(v):
            return v.model_dump() if hasattr(v, "model_dump") else v
        return {
            "ticker": self.ticker,
            "started_at": self.started.isoformat(),
            "latency_s": round((datetime.now(timezone.utc) - self.started).total_seconds(), 2),
            "cost_usd": round(self.cost_usd, 6),
            "error": self.error,
            "prompt_versions": prompts.versions(),
            "calls": self.calls,
            "revisions": self.revisions,
            "evidence": dump(self.state.get("evidence")),
            "bull": dump(self.state.get("bull")),
            "bear": dump(self.state.get("bear")),
            "samples": [dump(s) for s in self.state.get("samples", [])],
            "votes": self.state.get("votes"),
            "verdict": dump(self.state.get("verdict")),
        }

    def save(self) -> Path:
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        path = RUNS_DIR / f"{self.ticker}_{self.started.astimezone():%Y%m%d_%H%M%S}.json"
        path.write_text(json.dumps(self.to_dict(), indent=1, default=str))
        return path


def saved_runs() -> list[Path]:
    """Newest first (by file time; names start with the ticker, not the time)."""
    if not RUNS_DIR.exists():
        return []
    return sorted(RUNS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
