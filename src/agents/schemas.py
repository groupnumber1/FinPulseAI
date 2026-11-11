"""Data shapes for the verdict pipeline (Phase 4 of docs/roadmap.md).

Research gathers an EvidenceBundle from the warehouse tools. Bull, Bear and
the Judge answer with the models below, which are also the structured-output
schemas sent to the LLM, so their answers arrive already validated. Every
point cites evidence ids and lists each number it uses as a Figure, which is
what lets the Verifier check the numbers in code.
"""
from typing import Literal

from pydantic import BaseModel, Field

Rating = Literal["healthy", "watch", "at_risk"]
# Most cautious first: a tied vote resolves to the more cautious rating.
RATINGS_BY_CAUTION: tuple[Rating, ...] = ("at_risk", "watch", "healthy")


class EvidenceItem(BaseModel):
    """One citable piece of evidence. Numeric items (financials, prices)
    carry `values`; text items (risk passages, news) carry `text`."""
    id: str                                   # "F1", "P1", "R1", "N1"
    kind: Literal["financials", "price", "risk", "news"]
    label: str                                # e.g. "Quarter FY2026 Q3 (10-Q)"
    values: dict[str, float | None] = {}
    text: str | None = None
    source: str                               # filing URL or article URL
    as_of: str | None = None                  # period end, price date, publish time


class EvidenceBundle(BaseModel):
    ticker: str
    company: str
    items: list[EvidenceItem]
    notes: list[str] = []                     # gaps the agents must state, e.g. no risk text

    def get(self, evidence_id: str) -> EvidenceItem | None:
        return next((i for i in self.items if i.id == evidence_id), None)


class Figure(BaseModel):
    """A number used in a point, tied to where it came from."""
    evidence_id: str = Field(description="The evidence item the number comes from, e.g. F1.")
    field: str = Field(description="The value's name in that item, e.g. revenue or net_margin. "
                                   "For risk and news items, use \"text\".")
    as_written: str = Field(description="The number exactly as it appears in the point's text, e.g. $24.2B or -0.5%.")


class Point(BaseModel):
    text: str = Field(description="One sentence. Every number in it must also be listed in figures.")
    evidence_ids: list[str] = Field(description="Evidence items this point relies on.")
    figures: list[Figure] = Field(description="Every number in the text, with its source. Empty if the text has no numbers.")


class Case(BaseModel):
    """Bull's or Bear's argument."""
    points: list[Point] = Field(description="3 to 5 points, strongest first.")


class JudgeVerdict(BaseModel):
    rating: Rating
    headline: str = Field(description="One short sentence a non-expert understands.")
    summary: str = Field(description="Two or three sentences explaining the rating. Every number must also appear in a key point's figures.")
    key_points: list[Point] = Field(description="3 to 5 points that decided the rating.")
    bull_points: list[Point] = Field(description="The 2 strongest points from the Bull case, as used on the card.")
    bear_points: list[Point] = Field(description="The 2 strongest points from the Bear case, as used on the card.")
    caveats: list[str] = Field(description="Gaps or limits in the evidence, e.g. prices as of an older date. May be empty.")


class Verdict(BaseModel):
    """The verified result shown as the verdict card."""
    ticker: str
    company: str
    rating: Rating
    votes: dict[str, int]                     # rating -> how many of the Judge samples chose it
    confidence: Literal["high", "medium", "low"]
    verdict: JudgeVerdict
    evidence: EvidenceBundle
    attempts: int                             # Judge revisions needed to pass the Verifier (0 = none)
