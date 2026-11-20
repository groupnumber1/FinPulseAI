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
# An empty value (e.g. copied from a template) means the default, not a crash.
RUN_BUDGET_USD = float(os.getenv("AGENT_RUN_BUDGET_USD") or "0.25")


def anthropic_client():
    """A real Claude client. With LANGSMITH_TRACING=true (and LANGSMITH_API_KEY)
    every call is also traced to LangSmith: prompt, answer, tokens, time."""
    import anthropic  # only for real calls
    client = anthropic.Anthropic()
    if os.getenv("LANGSMITH_TRACING", "").lower() == "true":
        from langsmith.wrappers import wrap_anthropic
        client = wrap_anthropic(client)
    return client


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
    """Running cost of one pipeline run, and the record of every paid call.

    Each call reserves RESERVE_PER_CALL_USD before it starts, under a lock, so
    calls made in parallel (the five Judge samples) can't all pass the cap
    check before any of them is paid for. The reservation is replaced by the
    real cost when the call returns. Every paid call is recorded here even if
    the run fails later, so the saved cost is always the true one."""

    RESERVE_PER_CALL_USD = 0.01   # a Judge call costs ~$0.003; leaves room

    def __init__(self, cap_usd: float = RUN_BUDGET_USD):
        self.cap_usd, self.total_usd, self.reserved_usd = cap_usd, 0.0, 0.0
        self.records: list[dict] = []
        self._lock = threading.Lock()

    def reserve(self) -> None:
        with self._lock:
            if self.total_usd + self.reserved_usd + self.RESERVE_PER_CALL_USD > self.cap_usd:
                raise BudgetExceeded(f"run spent ${self.total_usd:.4f} (+${self.reserved_usd:.2f} in "
                                     f"flight), cap is ${self.cap_usd:.2f}")
            self.reserved_usd += self.RESERVE_PER_CALL_USD

    def settle(self, record: dict | None) -> None:
        """Release a reservation; `record` is the paid call, or None if no
        answer came back (nothing to pay)."""
        with self._lock:
            self.reserved_usd -= self.RESERVE_PER_CALL_USD
            if record is not None:
                self.total_usd += record["cost_usd"]
                self.records.append(record)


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
            self._client = anthropic_client()
        return self._client

    def structured(self, *, role, system, evidence, task, schema, effort):
        self.spend.reserve()
        started = time.monotonic()
        try:
            resp = self._call(system, evidence, task, schema, effort)
        except Exception:
            self.spend.settle(None)
            raise
        usage = resp.usage.model_dump()
        record = {"role": role, "model": MODEL, "effort": effort, "stop_reason": resp.stop_reason,
                  "latency_s": round(time.monotonic() - started, 2), "usage": usage,
                  "cost_usd": cost_usd(usage)}
        self.spend.settle(record)         # paid for, even if the answer is unusable
        if resp.stop_reason != "end_turn" or resp.parsed_output is None:
            raise LLMError(f"{role}: no valid answer (stop_reason={resp.stop_reason})")
        return resp.parsed_output, record

    def _call(self, system, evidence, task, schema, effort):
        return self._get_client().messages.parse(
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
