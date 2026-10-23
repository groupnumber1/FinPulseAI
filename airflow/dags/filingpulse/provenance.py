"""Content hashing + provenance columns for raw rows.

Adapted from Assignment_02's get_file_hash() / update_provenance(). Instead of a
local provenance.json (not durable inside Airflow containers), the provenance
fields are added to each row and land in Snowflake alongside the data.

Main use: compare content_hash with what's already in RAW_RISK_FACTORS to skip
re-loading unchanged Item 1A text, and to trace any mart value back to its source URL.
"""
import hashlib
from datetime import datetime, timezone


def content_hash(content: str | bytes) -> str:
    """SHA256 hex digest of text or bytes."""
    if isinstance(content, str):
        content = content.encode("utf-8")
    return hashlib.sha256(content).hexdigest()


def with_provenance(row: dict, source_url: str, content: str | bytes | None = None) -> dict:
    """Return a copy of row with source_url, extracted_at and (optionally) content_hash."""
    out = dict(row)
    out["source_url"] = source_url
    out["extracted_at"] = datetime.now(timezone.utc).isoformat()
    if content is not None:
        out["content_hash"] = content_hash(content)
    return out
