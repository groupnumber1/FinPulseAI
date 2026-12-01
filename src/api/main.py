"""FinPulseAI backend API (FastAPI): the same agents, tools and limits as the
chat app, for any client.

    uv run --env-file .env uvicorn api.main:app --app-dir src --port 8000
    # interactive docs: http://localhost:8000/docs

Sign in with an app account (POST /auth/token) and send the token as
"Authorization: Bearer <token>". Every route except /health needs it. Questions
count toward the same daily spend cap as the chat app (APP_DAILY_BUDGET_USD).
Errors never include internal details.
"""
import os
import sys
import threading
import time
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents import chat, guard, usage, users, verdict_store, voice  # noqa: E402
from extract.companies import companies  # noqa: E402

app = FastAPI(
    title="FinPulseAI API",
    version="1.0",
    description="Plain-English financial health of US companies, from their SEC filings. "
                "Every number in an answer is checked against the data. Not investment advice.",
)
bearer = HTTPBearer(auto_error=False)

MAX_LOGIN_FAILURES = 5          # per client address, per LOGIN_WINDOW_S
LOGIN_WINDOW_S = 600
MAX_RECORDINGS_PER_HOUR = 20   # per user, to protect the speech-to-text credits
CONVERSATION_TTL_S = 3600       # a conversation is forgotten after an hour without questions
MAX_CONVERSATIONS = 500

_lock = threading.Lock()
_login_failures: dict[str, list[float]] = {}
_conversations: dict[tuple[str, str], tuple[float, chat.ChatSession]] = {}
_recordings: dict[str, list[float]] = {}


# --- request and response bodies ----------------------------------------------

class TokenRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_hours: int = users.PASS_HOURS


class Company(BaseModel):
    ticker: str
    name: str
    sector: str


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    conversation_id: str | None = Field(default=None, max_length=64,
                                        description="Send back the id from the last answer to ask a follow-up.")


class ChatResponse(BaseModel):
    conversation_id: str
    answer: str
    verdicts: list[dict]
    unverified: list[str] = Field(description="Figures the number check couldn't match to the data")
    tools_used: list[str]
    cost_usd: float
    rating_history: dict[str, list[dict]] = Field(default_factory=dict,
                                                  description="Rating changes over time, per card in `verdicts`")


class Me(BaseModel):
    username: str
    admin: bool
    can_ask: bool = Field(description="False once today's AI budget is used up")
    voice: bool = Field(description="Whether /transcribe is set up")


class NewUser(BaseModel):
    username: str = Field(min_length=2, max_length=32)
    password: str | None = Field(default=None, max_length=256,
                                 description="Leave empty to have a password generated and returned once")


# --- sign-in -------------------------------------------------------------------

def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
    name = users.read_pass(creds.credentials) if creds else None
    if not name:
        raise HTTPException(401, "Sign in first: POST /auth/token, then send 'Authorization: Bearer <token>'.",
                            headers={"WWW-Authenticate": "Bearer"})
    return name


@app.post("/auth/token", response_model=Token, tags=["auth"])
def sign_in(body: TokenRequest, request: Request) -> Token:
    """Exchange an app username and password for a 12-hour token."""
    client = request.client.host if request.client else "unknown"
    now = time.time()
    with _lock:
        recent = [t for t in _login_failures.get(client, []) if now - t < LOGIN_WINDOW_S]
        _login_failures[client] = recent
        if len(recent) >= MAX_LOGIN_FAILURES:
            raise HTTPException(429, "Too many failed sign-ins. Try again in a few minutes.")
    name = users.check(body.username, body.password)
    token = users.make_pass(name) if name else None
    if not token:
        with _lock:
            _login_failures[client].append(now)
        raise HTTPException(401, "That username or password isn't right.")
    return Token(access_token=token)


def admin_user(user: str = Depends(current_user)) -> str:
    if not users.is_admin(user):
        raise HTTPException(403, "Only admins can manage users.")
    return user


@app.get("/me", response_model=Me, tags=["auth"])
def who_am_i(user: str = Depends(current_user)) -> Me:
    """Who the token belongs to, and what they can do right now."""
    return Me(username=user, admin=users.is_admin(user), can_ask=guard.DailySpend().can_ask(),
              voice=voice.enabled())


# --- data ----------------------------------------------------------------------

@app.get("/health", tags=["meta"])
def health() -> dict:
    """Is the service up. No sign-in needed."""
    return {"status": "ok"}


@app.get("/companies", response_model=list[Company], tags=["data"])
def list_companies(user: str = Depends(current_user)) -> list[Company]:
    """The companies FinPulseAI covers."""
    return [Company(ticker=t, name=c.display_name, sector=c.sector) for t, c in companies().items()]


@app.get("/verdicts/{ticker}", tags=["data"])
def saved_verdict(ticker: str, user: str = Depends(current_user)) -> dict:
    """The latest saved verdict card for a company, with its rating history.
    Free: no AI call. Ask /chat to make a new one."""
    ticker = ticker.upper()
    if ticker not in companies():
        raise HTTPException(404, f"FinPulseAI doesn't cover {ticker}. See /companies.")
    if not verdict_store.enabled():
        raise HTTPException(503, "Saved verdicts aren't set up on this server.")
    key = verdict_store.key_for(ticker)
    # The newest card for the current filing, even past the 7-day reuse window
    # (then "current": false, and /chat would make a fresh one).
    record = verdict_store.find(key, max_age_days=365)
    if not record:
        raise HTTPException(404, f"No saved verdict for {ticker} yet. Ask about it in /chat.")
    current = verdict_store.find(key) is not None
    return {"made_at": record["started_at"], "current": current, "verdict": record["verdict"],
            "rating_history": verdict_store.changes(verdict_store.history(ticker))}


@app.get("/prices/{ticker}", tags=["data"])
def price_history(ticker: str, days: int = 365, user: str = Depends(current_user)) -> list[dict]:
    """Daily share prices for the last `days` calendar days (oldest first)."""
    from tools import warehouse

    ticker = ticker.upper()
    if ticker not in companies():
        raise HTTPException(404, f"FinPulseAI doesn't cover {ticker}. See /companies.")
    try:
        return warehouse.get_price_history(ticker, days)
    except warehouse.ToolInputError as e:
        raise HTTPException(422, str(e)) from None


def _history(ticker: str) -> list[dict]:
    try:
        return verdict_store.changes(verdict_store.history(ticker)) if verdict_store.enabled() else []
    except Exception:
        return []


# --- chat ----------------------------------------------------------------------

def _session(user: str, conversation_id: str | None) -> tuple[str, chat.ChatSession]:
    """A follow-up reuses its conversation (the agent remembers the last turns);
    conversations belong to one user and expire after an hour."""
    now = time.time()
    with _lock:
        for k in [k for k, (seen, _) in _conversations.items() if now - seen > CONVERSATION_TTL_S]:
            del _conversations[k]
        if conversation_id and (user, conversation_id) in _conversations:
            session = _conversations[(user, conversation_id)][1]
        else:
            if len(_conversations) >= MAX_CONVERSATIONS:
                oldest = min(_conversations, key=lambda k: _conversations[k][0])
                del _conversations[oldest]
            conversation_id, session = uuid.uuid4().hex[:16], chat.ChatSession()
        _conversations[(user, conversation_id)] = (now, session)
    return conversation_id, session


@app.post("/chat", response_model=ChatResponse, tags=["chat"])
def ask(body: ChatRequest, request: Request, user: str = Depends(current_user)) -> ChatResponse:
    """Ask a question in plain English. Health questions come back with a
    verdict card. Costs about $0.002 (a new card about $0.02), counted toward
    the daily cap."""
    daily = guard.DailySpend()
    if not daily.can_ask():
        raise HTTPException(429, "Today's AI budget is used up. Saved verdicts (/verdicts) still work.")
    conversation_id, session = _session(user, body.conversation_id)
    question, started = body.question.strip(), time.monotonic()
    source = "app" if request.headers.get("x-client") == "app" else "api"   # for the usage log
    try:
        answer = session.ask(question)
    except Exception as e:
        usage.record(source, user, question, latency_s=time.monotonic() - started, error=type(e).__name__)
        raise
    daily.add(answer.cost_usd)
    usage.record(source, user, question, answer, latency_s=time.monotonic() - started)
    return ChatResponse(conversation_id=conversation_id, answer=answer.text,
                        verdicts=[v.model_dump() for v in answer.verdicts], unverified=answer.unverified,
                        tools_used=list(dict.fromkeys(t["name"] for t in answer.tool_calls)),
                        cost_usd=round(answer.cost_usd, 6),
                        rating_history={v.ticker: _history(v.ticker) for v in answer.verdicts})


@app.post("/transcribe", tags=["chat"])
async def transcribe(request: Request, user: str = Depends(current_user)) -> dict:
    """Speech to text for a spoken question: send the recording as the raw
    body (Content-Type: audio/wav, at most 60 seconds). Returns the text to
    check before asking it; nothing is sent to Claude. Recordings aren't saved."""
    if not voice.enabled():
        raise HTTPException(503, "Voice questions aren't set up on this server.")
    now = time.time()
    with _lock:
        recent = [t for t in _recordings.get(user, []) if now - t < 3600]
        if len(recent) >= MAX_RECORDINGS_PER_HOUR:
            raise HTTPException(429, "Voice limit for this hour reached. Please type your question.")
        _recordings[user] = recent + [now]
    wav = await request.body()
    try:
        return {"text": voice.transcribe(wav)}
    except voice.VoiceError as e:
        raise HTTPException(422, str(e)) from None


# --- admin ---------------------------------------------------------------------

@app.get("/admin/users", tags=["admin"])
def all_users(admin: str = Depends(admin_user)) -> list[dict]:
    """Every account: username, date added, admin or not. Admins only."""
    return [{"username": n, "added": d, "admin": users.is_admin(n)} for n, d in users.list_users()]


@app.post("/admin/users", tags=["admin"], status_code=201)
def create_user(body: NewUser, admin: str = Depends(admin_user)) -> dict:
    """Add an account (or set a new password for an existing one). Without a
    password, one is generated and returned once. Admins only."""
    password = body.password or users.new_password()
    try:
        users.add(body.username, password)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return {"username": body.username.strip().lower(), "password": None if body.password else password}


@app.delete("/admin/users/{username}", tags=["admin"], status_code=204)
def delete_user(username: str, admin: str = Depends(admin_user)) -> None:
    """Remove an account; its tokens stop working at once. Admins only, and
    never your own account."""
    if username.strip().lower() == admin:
        raise HTTPException(422, "You can't remove your own account.")
    if not users.remove(username):
        raise HTTPException(404, "No such user.")


@app.exception_handler(Exception)
def unexpected(request: Request, exc: Exception) -> JSONResponse:
    """Anything unexpected: a plain message, never a traceback or internal detail."""
    return JSONResponse(status_code=500, content={"detail": "Something went wrong. Please try again."})
