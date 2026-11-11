"""Render a verified Verdict as a plain-text card (the Streamlit card in
Phase 6 shows the same fields)."""
from agents.schemas import Point, Verdict

LABEL = {"healthy": "HEALTHY", "watch": "WATCH", "at_risk": "AT RISK"}


def _points(points: list[Point]) -> list[str]:
    return [f"  • {p.text} [{', '.join(p.evidence_ids)}]" for p in points]


def render(v: Verdict) -> str:
    agree = v.votes.get(v.rating, 0)
    total = sum(v.votes.values())
    sources = {i.id: i for i in v.evidence.items}
    cited = sorted({e for p in v.verdict.key_points + v.verdict.bull_points + v.verdict.bear_points
                    for e in p.evidence_ids if e in sources}, key=lambda e: (e[0], int(e[1:])))
    lines = [
        f"{v.company} ({v.ticker})",
        f"VERDICT: {LABEL[v.rating]}   Confidence: {v.confidence} ({agree} of {total} Judge samples agree)",
        "",
        v.verdict.headline,
        v.verdict.summary,
        "",
        "Why:", *_points(v.verdict.key_points),
        "Bull:", *_points(v.verdict.bull_points),
        "Bear:", *_points(v.verdict.bear_points),
    ]
    if v.verdict.caveats:
        lines += ["Caveats:", *[f"  • {c}" for c in v.verdict.caveats]]
    lines += ["Sources:", *[f"  [{e}] {sources[e].label}: {sources[e].source}" for e in cited]]
    return "\n".join(lines)
