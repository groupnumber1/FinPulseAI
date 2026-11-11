"""Prompt files (src/agents/prompts/*.md) and the text the LLM sees.

The system prompt and the rendered evidence are identical for every call in
one run (Bull, Bear, five Judge samples, revisions), so they form a cached
prefix: role instructions come after it. Rendering must be deterministic
(fixed order, fixed formatting) or the cache misses.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

from agents.schemas import Case, EvidenceBundle, EvidenceItem, JudgeVerdict
from agents.verifier import PERCENT_FIELDS, RATIO_FIELDS

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"
_VERSION = re.compile(r"<!--\s*version:\s*(\S+)\s*-->\s*")


@lru_cache(maxsize=None)
def load(name: str) -> tuple[str, str]:
    """(text, version) of prompts/<name>.md; the version comment is stripped."""
    raw = (PROMPT_DIR / f"{name}.md").read_text()
    m = _VERSION.match(raw)
    if not m:
        raise ValueError(f"prompts/{name}.md has no '<!-- version: ... -->' first line")
    return raw[m.end():].strip(), m.group(1)


def versions() -> dict[str, str]:
    return {p.stem: load(p.stem)[1] for p in sorted(PROMPT_DIR.glob("*.md"))}


def _money(v: float) -> str:
    sign, a = ("-" if v < 0 else ""), abs(v)
    for limit, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if a >= limit:
            return f"{sign}${a / limit:,.2f}{suffix}"
    return f"{sign}${a:,.2f}"


def format_value(field: str, value: float | None) -> str:
    if value is None:
        return "unknown"
    if field in PERCENT_FIELDS:
        return f"{value * 100:.2f}%"
    if field in RATIO_FIELDS:
        return f"{value:.2f}"
    return _money(value)


def _item(item: EvidenceItem) -> str:
    head = f"[{item.id}] {item.label}" + (f" (as of {item.as_of})" if item.as_of else "")
    lines = [head, f"source: {item.source}"]
    lines += [f"{field}: {format_value(field, v)}" for field, v in item.values.items()]
    if item.text:
        lines.append("text: " + item.text.replace("\n", " "))
    return "\n".join(lines)


def render_evidence(bundle: EvidenceBundle) -> str:
    parts = [f"Company: {bundle.company} ({bundle.ticker})",
             "Financial quarters are newest first (F1 is the latest)."]
    if bundle.notes:
        parts.append("Notes about the evidence:\n" + "\n".join(f"- {n}" for n in bundle.notes))
    parts += [_item(i) for i in bundle.items]
    return "EVIDENCE BUNDLE\n\n" + "\n\n".join(parts)


def render_case(case: Case) -> str:
    return json.dumps(case.model_dump(), indent=1)


def bull_task() -> str:
    return load("bull")[0]


def bear_task() -> str:
    return load("bear")[0]


def judge_task(bull: Case, bear: Case) -> str:
    return (f"{load('judge')[0]}\n\nBULL CASE\n{render_case(bull)}\n\nBEAR CASE\n{render_case(bear)}")


def revise_task(bull: Case, bear: Case, previous: JudgeVerdict, errors: list[str]) -> str:
    fix = load("revise")[0].format(rating=previous.rating, errors="\n".join(f"- {e}" for e in errors))
    return (f"{judge_task(bull, bear)}\n\nYOUR PREVIOUS CARD\n"
            f"{json.dumps(previous.model_dump(), indent=1)}\n\n{fix}")
