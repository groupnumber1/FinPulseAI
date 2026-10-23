"""Retriever used by the Research Agent.

TODO: load the index built by rag/ingest.py and return the top-k chunks for a query.
"""


def retrieve(query: str, k: int = 4) -> list[str]:
    raise NotImplementedError
