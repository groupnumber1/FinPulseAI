"""LLM client factory.

TODO: return a chat model based on LLM_PROVIDER / LLM_MODEL env vars
(e.g. langchain-anthropic's ChatAnthropic or langchain-openai's ChatOpenAI).
Keep API keys in env vars only.
"""
import os


def get_llm():
    provider = os.getenv("LLM_PROVIDER", "anthropic")
    model = os.getenv("LLM_MODEL")
    raise NotImplementedError(f"TODO: build chat model for {provider}/{model}")
