"""Minimal Anthropic Messages API client over `requests` (already a project
dependency, so no SDK install). Retries rate limits and overloads."""
import os
import random
import time

import requests

API_URL = "https://api.anthropic.com/v1/messages"
MODEL = os.getenv("LLM_MODEL") or "claude-haiku-5-5"
# USD per million tokens, Claude Haiku 5.5 for prompts up to 100k tokens
# (platform.claude.com/docs/en/about-claude/pricing, checked 2026-11-05).
PRICE_PER_MTOK = {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.125}
RETRY_STATUSES = {429, 500, 502, 503, 529}
MAX_ATTEMPTS = 6


class LLMError(RuntimeError):
    pass


def create_message(**body) -> dict:
    headers = {
        "x-api-key": os.environ["ANTHROPIC_API_KEY"],
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    body.setdefault("model", MODEL)
    for attempt in range(MAX_ATTEMPTS):
        try:
            r = requests.post(API_URL, headers=headers, json=body, timeout=180)
        except requests.RequestException as exc:
            if attempt == MAX_ATTEMPTS - 1:
                raise LLMError(f"request failed: {exc}") from exc
        else:
            if r.ok:
                return r.json()
            if r.status_code not in RETRY_STATUSES or attempt == MAX_ATTEMPTS - 1:
                raise LLMError(f"HTTP {r.status_code}: {r.text[:500]}")
            retry_after = r.headers.get("retry-after")
            if retry_after and retry_after.isdigit():
                time.sleep(int(retry_after))
                continue
        time.sleep(min(60, 2 ** attempt) + random.random())
    raise LLMError("unreachable")


def cost_usd(usage: dict) -> float:
    return (
        usage.get("input_tokens", 0) * PRICE_PER_MTOK["input"]
        + usage.get("output_tokens", 0) * PRICE_PER_MTOK["output"]
        + usage.get("cache_read_input_tokens", 0) * PRICE_PER_MTOK["cache_read"]
        + usage.get("cache_creation_input_tokens", 0) * PRICE_PER_MTOK["cache_write"]
    ) / 1_000_000
