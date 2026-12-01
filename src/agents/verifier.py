"""Verifier: check every number in a verdict against the evidence, in code.

Two rules, applied to every point and to the summary:
1. Each listed Figure must match its evidence: the cited item and field
   exist, and the written number equals the stored value at the precision it
   was written with ("$24.2B" for 24,188,000,000 passes; "$25B" doesn't).
   For risk and news items, the number must appear in that item's text; a
   range of two numbers ("$15.0-$16.0 billion") is allowed, both ends checked.
2. Every number in the prose must be one of the point's Figures (the summary
   may use any figure on the card), so a number can't slip in unlisted.

Years, quarters ("Q3", "FY2026"), dates ("2026-11-03", "Nov. 2"), form names
("10-K") and evidence ids ("F1") aren't figures and are skipped. Caveats are
checked like prose: they're on the card too. Figures are compared with their sign; prose
numbers by size only ("fell 0.5%" for -0.5% is fine). Wording like
"grew" vs "fell" is not checked.
"""
import re

from agents.schemas import EvidenceBundle, Figure, JudgeVerdict, Point

PERCENT_FIELDS = {"operating_margin", "net_margin", "revenue_growth_yoy",
                  "net_income_growth_yoy", "return_1y"}
RATIO_FIELDS = {"current_ratio", "debt_to_equity"}
SCALE = {"t": 1e12, "trillion": 1e12, "b": 1e9, "bn": 1e9, "billion": 1e9,
         "m": 1e6, "mn": 1e6, "million": 1e6, "k": 1e3, "thousand": 1e3}
RELATIVE_SLACK = 0.001   # rounding in our own formatting

_NUMBER = re.compile(
    r"(?<![A-Za-z0-9.])(?P<sign>[-−+])?(?P<cur>\$)?(?P<num>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<dec>\d+))?"
    # Case-insensitive: "$24.2b" and "$24.2Bn" are $24.2 billion, not $24.
    r"\s?(?P<suffix>%|(?i:x|trillion|billion|million|thousand|bn|mn|[tbmk])\b)?"
    r"(?![A-Za-z0-9])(?!-[KQ])",
)
# Dates are blanked out before numbers are read: "2026-11-03" isn't 11 and 3.
_DATE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}(?:[T ][\d:.]+(?:Z|[+-]\d{2}:?\d{2})?)?\b"
    r"|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?\b"
    r"(?:\s*(?:-|–|to)\s*\d{1,2}(?:st|nd|rd|th)?\b)?(?:,?\s+\d{4})?"   # "November 28 to 30, 2026"
)


def _without_dates(text: str) -> str:
    return _DATE.sub(lambda m: " " * len(m.group(0)), text or "")


class Parsed:
    def __init__(self, m: re.Match):
        digits = m["num"].replace(",", "")
        self.decimals = len(m["dec"] or "")
        base = float(f"{digits}.{m['dec']}" if m["dec"] else digits)
        suffix = (m["suffix"] or "").lower()
        self.percent = suffix == "%"
        self.scale = SCALE.get(suffix, 1.0)
        self.currency = bool(m["cur"])
        self.negative = m["sign"] in ("-", "−")
        self.magnitude = base * self.scale            # % values stay in percent units
        self.half_unit = 0.5 * 10 ** -self.decimals * self.scale
        self.year_like = (not self.currency and not suffix and self.decimals == 0
                          and "," not in m["num"] and 1990 <= base <= 2100)

    @property
    def value(self) -> float:
        return -self.magnitude if self.negative else self.magnitude


_RANGE_GAP = re.compile(r"\s*(?:-|–|—|to)\s*")


def _read(text: str) -> list[tuple[re.Match, Parsed]]:
    """Every number with its match. In a range written with one unit
    ("$15.0-$16.0 billion", "3 to 4%"), the unit applies to both ends, so
    every check reads it the same way."""
    clean = _without_dates(text)
    matches = list(_NUMBER.finditer(clean))
    parsed = [Parsed(m) for m in matches]
    for i in range(len(matches) - 1):
        m1, m2, p1, p2 = matches[i], matches[i + 1], parsed[i], parsed[i + 1]
        if not m1["suffix"] and m2["suffix"] and _RANGE_GAP.fullmatch(clean[m1.end():m2.start()]):
            p1.magnitude *= p2.scale
            p1.half_unit *= p2.scale
            p1.scale, p1.percent = p2.scale, p2.percent
    return list(zip(matches, parsed))


def numbers_in(text: str) -> list[Parsed]:
    """Numbers in prose, skipping years, quarters, form names and ids."""
    return [p for _, p in _read(text) if not p.year_like]


def _close(written: float, half_unit: float, expected: float) -> bool:
    return abs(written - expected) <= half_unit + abs(expected) * RELATIVE_SLACK + 1e-12


def _check_figure(fig: Figure, bundle: EvidenceBundle) -> str | None:
    item = bundle.get(fig.evidence_id)
    if item is None:
        return f"cites {fig.evidence_id}, which is not in the evidence"
    parsed = numbers_in(fig.as_written)
    if item.kind in ("risk", "news"):
        # News quotes ranges ("guidance of $15.0-$16.0 billion"): up to two
        # numbers, each of which must appear in the item's text. A unit
        # written once ("billion", "%") applies to both ends.
        if not parsed:
            # Only years ("2030 to 2031"): prose skips them, but listed as a
            # figure they must still come from the item's text.
            years = re.findall(r"\b(?:19|20)\d{2}\b", fig.as_written)
            if years and all(y in (item.text or "") for y in years):
                return None
            return f"figure {fig.as_written!r} should be one number or a range of two"
        if len(parsed) > 2:
            return f"figure {fig.as_written!r} should be one number or a range of two"
        text_numbers = numbers_in(item.text or "")
        for w in parsed:
            if not any(_close(w.magnitude, max(w.half_unit, t.half_unit), t.magnitude)
                       and w.percent == t.percent for t in text_numbers):
                return f"{fig.as_written!r} does not appear in {item.id} ({item.label})"
        return None
    if len(parsed) != 1:
        return f"figure {fig.as_written!r} should be exactly one number"
    w = parsed[0]
    if fig.field not in item.values:
        return f"{item.id} has no field {fig.field!r}"
    expected = item.values[fig.field]
    if expected is None:
        return f"{item.id}.{fig.field} is unknown (null) in the evidence, so it can't be cited"
    if fig.field in PERCENT_FIELDS:
        if not w.percent:
            return f"{fig.as_written!r} for {item.id}.{fig.field} should be a percentage"
        ok = _close(w.value, w.half_unit, expected * 100)
    else:
        ok = not w.percent and _close(w.value, w.half_unit, expected)
    return None if ok else (f"{fig.as_written!r} does not match {item.id}.{fig.field} "
                            f"= {format_value(fig.field, expected)}")


def _money(v: float) -> str:
    sign, a = ("-" if v < 0 else ""), abs(v)
    for limit, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if a >= limit:
            return f"{sign}${a / limit:,.2f}{suffix}"
    return f"{sign}${a:,.2f}"


def format_value(field: str, value: float | None) -> str:
    """How a value is shown to the LLM, in the evidence and in check errors alike."""
    if value is None:
        return "unknown"
    if field in PERCENT_FIELDS:
        return f"{value * 100:.2f}%"
    if field in RATIO_FIELDS:
        return f"{value:.2f}"
    return _money(value)


def _unlisted(text: str, figures: list[Figure]) -> list[str]:
    allowed = [n for f in figures for n in numbers_in(f.as_written)]
    return [f"the number {m.group(0).strip()!r} is not listed in figures"
            for m, n in _read(text)
            if not n.year_like and not any(
                n.percent == a.percent and _close(n.magnitude, max(n.half_unit, a.half_unit), a.magnitude)
                for a in allowed)]


def check_point(point: Point, bundle: EvidenceBundle, where: str) -> list[str]:
    errors = [f"{where}: cites {e}, which is not in the evidence"
              for e in point.evidence_ids if bundle.get(e) is None]
    errors += [f"{where}: {err}" for f in point.figures if (err := _check_figure(f, bundle))]
    errors += [f"{where}: {err}" for err in _unlisted(point.text, point.figures)]
    return errors


def verify(verdict: JudgeVerdict, bundle: EvidenceBundle) -> list[str]:
    """Every problem found; an empty list means the verdict passes."""
    errors = []
    sections = (("key point", verdict.key_points), ("bull point", verdict.bull_points),
                ("bear point", verdict.bear_points))
    for name, points in sections:
        for n, point in enumerate(points, start=1):
            errors += check_point(point, bundle, f"{name} {n}")
    card_figures = [f for _, points in sections for p in points for f in p.figures]
    errors += [f"summary: {err}" for err in _unlisted(verdict.summary, card_figures)]
    errors += [f"headline: {err}" for err in _unlisted(verdict.headline, card_figures)]
    for n, caveat in enumerate(verdict.caveats, start=1):
        errors += [f"caveat {n}: {err}" for err in _unlisted(caveat, card_figures)]
    return errors
