"""FilingPulse AI backend."""
from fastapi import FastAPI

from backend.app.routers import analysis, companies

app = FastAPI(title="FilingPulse AI")

app.include_router(companies.router)
app.include_router(analysis.router)


@app.get("/health")
def health():
    return {"status": "ok"}

# TODO: CORS config if the frontend is ever served from a different origin.
