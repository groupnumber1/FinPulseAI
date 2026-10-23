"""Request/response models. TODO: flesh out fields to match fct_company_health columns."""
from pydantic import BaseModel


class CompareRequest(BaseModel):
    tickers: list[str]
    metrics: list[str] | None = None


class AnalyzeRequest(BaseModel):
    ticker: str
    question: str | None = None


class AnalyzeResponse(BaseModel):
    ticker: str
    verdict: str
    confidence: float
    bull_case: str
    bear_case: str
    judge_reasoning: str
    verified: bool
    verification_notes: str
