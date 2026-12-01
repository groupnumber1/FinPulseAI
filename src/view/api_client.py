"""The chat app's only way to the backend: HTTP calls to the FastAPI service
(src/api/main.py). The app holds no database or AI keys; the API does
everything, with the user's token.

API_URL: http://localhost:8000 when run locally, http://api:8000 in Docker.
Python's standard library only.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT_S = 120          # a new verdict card can take ~40 s


class ApiError(RuntimeError):
    """The API answered with an error, or couldn't be reached. `status` is the
    HTTP code (0 when unreachable) and the message is safe to show."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def base_url() -> str:
    return os.getenv("API_URL", "http://localhost:8000").rstrip("/")


def _call(method: str, path: str, token: str | None = None, body=None, raw: bytes | None = None,
          content_type: str = "application/json"):
    headers = {"Accept": "application/json", "X-Client": "app"}
    data = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    elif raw is not None:
        data = raw
        headers["Content-Type"] = content_type
    req = urllib.request.Request(base_url() + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            payload = resp.read()
            return json.loads(payload) if payload else None
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read()).get("detail")
        except Exception:
            detail = None
        if not isinstance(detail, str):
            detail = "Something went wrong. Please try again."
        raise ApiError(e.code, detail) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        raise ApiError(0, "The FinPulseAI service isn't reachable right now. Please try again in a moment.") from None


def sign_in(username: str, password: str) -> str:
    return _call("POST", "/auth/token", body={"username": username, "password": password})["access_token"]


def me(token: str) -> dict:
    return _call("GET", "/me", token)


def companies(token: str) -> list[dict]:
    return _call("GET", "/companies", token)


def saved_verdict(token: str, ticker: str) -> dict:
    return _call("GET", f"/verdicts/{urllib.parse.quote(ticker)}", token)


def prices(token: str, ticker: str, days: int = 365) -> list[dict]:
    return _call("GET", f"/prices/{urllib.parse.quote(ticker)}?days={int(days)}", token)


def ask(token: str, question: str, conversation_id: str | None) -> dict:
    return _call("POST", "/chat", token, body={"question": question, "conversation_id": conversation_id})


def transcribe(token: str, wav: bytes) -> str:
    return _call("POST", "/transcribe", token, raw=wav, content_type="audio/wav")["text"]


def list_users(token: str) -> list[dict]:
    return _call("GET", "/admin/users", token)


def add_user(token: str, username: str, password: str | None) -> dict:
    return _call("POST", "/admin/users", token, body={"username": username, "password": password or None})


def remove_user(token: str, username: str) -> None:
    _call("DELETE", f"/admin/users/{urllib.parse.quote(username)}", token)
