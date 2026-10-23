"""Build the RAG index from rag/corpus/.

TODO:
- Load markdown files in rag/corpus/ and chunk them (one chunk per concept/term section).
- Embed chunks (pick an embedding model; keys via env vars).
- Persist to a local vector store under rag/index/ (gitignored) - e.g. FAISS or Chroma,
  or use Snowflake Cortex vector search to keep everything in the warehouse.

Run: python -m rag.ingest
"""


def build_index() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    build_index()
