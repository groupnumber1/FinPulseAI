"""Endpoint that runs the full LangGraph Research -> Bull/Bear -> Judge -> Verifier pipeline.

TODO:
- Graph runs take a while: consider streaming (SSE) or a job id + polling endpoint.
- Follow-up questions: decide whether to rerun the graph with `question` set,
  or add a lighter Q&A path that reuses the previous state (LangGraph checkpointer).
"""
from fastapi import APIRouter

from agents.graph import run_analysis
from backend.app.schemas import AnalyzeRequest, AnalyzeResponse

router = APIRouter(prefix="/analyze", tags=["analysis"])


@router.post("", response_model=AnalyzeResponse)
def analyze(req: AnalyzeRequest):
    state = run_analysis(req.ticker.upper(), req.question)
    return AnalyzeResponse(ticker=req.ticker.upper(), **{k: state[k] for k in AnalyzeResponse.model_fields if k != "ticker"})
