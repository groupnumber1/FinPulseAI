"""The one place the agents call an LLM.

`AnthropicLLM` uses the official SDK's `messages.parse()`, which returns the
answer already validated against a Pydantic schema. The SDK is imported only
when a real call is made, so tests run with `ScriptedLLM`-style fakes and no
SDK or key. Every call is priced and counted against a per-run spending cap.
"""
import os
import threading
import time
from typing import Protocol

from pydantic import BaseModel

MODEL = os.getenv("LLM_MODEL") or "claude-haiku-5-5"
MAX_TOKENS = 16000          # never cut an answer off (2,000 truncated some in the experiment)
# USD per million tokens, Claude Haiku 5.5, prompts up to 100K tokens.
PRICE_PER_MTOK = {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.125}
RUN_BUDGET_USD = float(os.getenv("AGENT_RUN_BUDGET_USD", "0.25"))


class LLMError(RuntimeError):
    pass


class BudgetExceeded(LLMError):
    pass


def cost_usd(usage: dict) -> float:
    return (
        (usage.get("input_tokens") or 0) * PRICE_PER_MTOK["input"]
        + (usage.get("output_tokens") or 0) * PRICE_PER_MTOK["output"]
        + (usage.get("cache_read_input_tokens") or 0) * PRICE_PER_MTOK["cache_read"]
        + (usage.get("cache_creation_input_tokens") or 0) * PRICE_PER_MTOK["cache_write"]
    ) / 1_000_000


class Spend:
    """Running cost of one pipeline run; stops the run past the cap."""

    def __init__(self, cap_usd: float = RUN_BUDGET_USD):
        self.cap_usd, self.total_usd = cap_usd, 0.0
        self._lock = threading.Lock()

    def check(self) -> None:
        if self.total_usd >= self.cap_usd:
            raise BudgetExceeded(f"run spent ${self.total_usd:.4f}, cap is ${self.cap_usd:.2f}")

    def add(self, usd: float) -> None:
        with self._lock:
            self.total_usd += usd


class LLM(Protocol):
    def structured(self, *, role: str, system: str, evidence: str, task: str,
                   schema: type[BaseModel], effort: str) -> tuple[BaseModel, dict]:
        """(validated answer, call record with usage, cost and latency)."""


class AnthropicLLM:
    """`cache=False` for the verdict pipeline: its calls run in parallel
    (Bull with Bear, then the five Judge samples), so every call starts before
    any cache entry exists, and the Judge's prefix differs from Bull's anyway
    (the answer schema is part of it). The first live run (Boeing, 2026-11-11)
    wrote the cache on all 7 calls and read it on none, which cost ~8% more
    than not caching. Calls made one after another (the chat) should cache."""

    def __init__(self, spend: Spend | None = None, client=None, cache: bool = False):
        self.spend = spend or Spend()
        self._client = client
        self.cache = cache

    def _get_client(self):
        if self._client is None:
            import anthropic  # only for real calls
            self._client = anthropic.Anthropic()
        return self._client

    def structured(self, *, role, system, evidence, task, schema, effort):
        self.spend.check()
        started = time.monotonic()
        resp = self._get_client().messages.parse(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": [
                {"type": "text", "text": evidence,
                 **({"cache_control": {"type": "ephemeral"}} if self.cache else {})},
                {"type": "text", "text": task},
            ]}],
            output_format=schema,
            output_config={"effort": effort},
        )
        usage = resp.usage.model_dump()
        record = {"role": role, "model": MODEL, "effort": effort, "stop_reason": resp.stop_reason,
                  "latency_s": round(time.monotonic() - started, 2), "usage": usage,
                  "cost_usd": cost_usd(usage)}
        self.spend.add(record["cost_usd"])
        if resp.stop_reason != "end_turn" or resp.parsed_output is None:
            raise LLMError(f"{role}: no valid answer (stop_reason={resp.stop_reason})")
        return resp.parsed_output, record
