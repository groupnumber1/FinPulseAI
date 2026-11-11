"""Split 10-K Item 1A text into passages and embed them, for retrieval
(Phase 3 of docs/roadmap.md).

Embeddings are computed locally with an open-source model (fastembed, ONNX on
CPU; nothing leaves the machine) and stored in Snowflake, where similarity
search runs. Snowflake's own Cortex embedding functions aren't available on
trial accounts. The search tool (tools/warehouse.py) embeds the question with
the same model, which is why the model name is stored on every row.
"""
import json
import os
import re
from collections import Counter
from functools import lru_cache

from extract.config import DATA_DIR
from extract.provenance import with_provenance

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
EMBEDDING_DIM = 384

# ~1,200 characters is ~300 tokens, inside the model's 512-token window, and
# about one risk (title + its explanation) per passage.
TARGET_CHARS = 1200
MAX_CHARS = 1800
# A short line after a passage already this long is treated as the next
# risk's title: start a new passage so the title stays with its explanation.
MIN_CHARS_BEFORE_TITLE_BREAK = 600
TITLE_MAX_CHARS = 250

_NOISE = (
    re.compile(r"^\d{1,3}$"),                           # bare page number
    re.compile(r"^table of contents$", re.IGNORECASE),
    re.compile(r"form 10-k\s*\|\s*\d+$", re.IGNORECASE),  # "Apple Inc. | 2026 Form 10-K | 5"
    re.compile(r"^[^A-Za-z]{0,3}$"),                    # stray punctuation
)
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+")
# A line that repeats this often in one Item 1A section is a running page
# header or footer ("TARGET CORPORATION", "Table of Contents"), not risk text.
# Real sentences don't repeat verbatim.
REPEATED_LINE_MIN_COUNT = 3
REPEATED_LINE_MAX_CHARS = 80


def _is_noise(line: str) -> bool:
    return any(p.search(line) for p in _NOISE)


def _split_long(paragraph: str) -> list[str]:
    """Break one over-long paragraph at sentence boundaries."""
    pieces, current = [], ""
    for sentence in _SENTENCE_END.split(paragraph):
        if current and len(current) + 1 + len(sentence) > TARGET_CHARS:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current)
    # A single sentence longer than MAX_CHARS is cut hard, so no piece can
    # exceed the model's window.
    return [p[i:i + MAX_CHARS] for p in pieces for i in range(0, len(p), MAX_CHARS)]


def _clean_lines(text: str) -> list[str]:
    """Item 1A text -> paragraphs: drop page noise and running headers/footers
    (short lines that repeat). Relies on sec_edgar._html_to_text keeping each
    sentence on one line; otherwise a repeated cross-reference fragment could
    look like a header."""
    lines = [line for line in (raw.strip() for raw in text.split("\n")) if line and not _is_noise(line)]
    counts = Counter(lines)
    return [
        line for line in lines
        if not (len(line) <= REPEATED_LINE_MAX_CHARS and counts[line] >= REPEATED_LINE_MIN_COUNT)
    ]


def split_passages(text: str) -> list[str]:
    """Item 1A text -> passages of whole paragraphs, ~TARGET_CHARS each."""
    paragraphs = []
    for line in _clean_lines(text):
        paragraphs.extend(_split_long(line) if len(line) > MAX_CHARS else [line])

    passages, current = [], ""
    for para in paragraphs:
        starts_new_risk = len(para) <= TITLE_MAX_CHARS and len(current) >= MIN_CHARS_BEFORE_TITLE_BREAK
        if current and (starts_new_risk or len(current) + 1 + len(para) > TARGET_CHARS):
            passages.append(current)
            current = para
        else:
            current = f"{current}\n{para}" if current else para
    if current:
        passages.append(current)
    return passages


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding  # heavy import; only when embedding

    cache_dir = os.getenv("FASTEMBED_CACHE_DIR", str(DATA_DIR / "models"))
    return TextEmbedding(EMBEDDING_MODEL, cache_dir=cache_dir)


def embed_passages(texts: list[str]) -> list[list[float]]:
    return [vec.tolist() for vec in _model().passage_embed(texts)]


def embed_query(text: str) -> list[float]:
    # bge models embed queries with an instruction prefix; query_embed adds it.
    return next(iter(_model().query_embed([text]))).tolist()


def build_passage_rows(risk_factor_rows: list[dict]) -> list[dict]:
    """One row per passage per 10-K, with its embedding as a JSON array."""
    rows = []
    for risk in risk_factor_rows:
        passages = split_passages(risk["risk_text"])
        for passage_no, (text, vector) in enumerate(zip(passages, embed_passages(passages))):
            rows.append(with_provenance({
                "accession_no": risk["accession_no"],
                "passage_no": passage_no,
                "ticker": risk["ticker"],
                "filed_date": risk["filed_date"],
                "passage_text": text,
                "embedding": json.dumps([round(x, 6) for x in vector]),
                "embedding_model": EMBEDDING_MODEL,
            }, source_url=risk["source_url"], content=text))
    return rows
