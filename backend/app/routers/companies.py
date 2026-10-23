"""Endpoints that call the MCP tools directly.

TODO: map NotImplementedError / unknown ticker / Snowflake errors to proper HTTP codes.
"""
from fastapi import APIRouter

from backend.app.schemas import CompareRequest
from mcp_tools import compare_companies, get_company_metrics, get_risk_language_diff

router = APIRouter(prefix="/companies", tags=["companies"])


@router.get("/{ticker}/metrics")
def company_metrics(ticker: str, periods: int = 4):
    return get_company_metrics(ticker.upper(), periods)


@router.get("/{ticker}/risk-diff")
def risk_diff(ticker: str):
    return get_risk_language_diff(ticker.upper())


@router.post("/compare")
def compare(req: CompareRequest):
    return compare_companies([t.upper() for t in req.tickers], req.metrics)
