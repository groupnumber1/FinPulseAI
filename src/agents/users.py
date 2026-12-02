"""App accounts: usernames and hashed passwords, plus a signed "stay signed in"
pass. Invite only: accounts are added from the terminal, there is no sign-up page.

    uv run --env-file .env python src/agents/users.py add shareena      # asks for the password
    uv run --env-file .env python src/agents/users.py list
    uv run --env-file .env python src/agents/users.py remove shareena

In Docker: docker compose exec api python src/agents/users.py add <name>
(the api container keeps the accounts; the app container is only the frontend)

Passwords are hashed with scrypt (Python's hashlib, no extra package) and a
random salt, and compared in constant time. The file lives in the data folder
(git-ignored, a Docker volume). The pass is "<user>.<expiry>.<HMAC>", signed with
APP_SESSION_SECRET, so it can't be forged or extended without the server's secret.
"""
import base64
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from extract.config import DATA_DIR  # noqa: E402

USERS_FILE = DATA_DIR / "users.json"
USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{1,31}$")
MIN_PASSWORD = 10
PASS_HOURS = 12
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)


def _load(path: Path | None = None) -> dict:
    try:
        return json.loads((path or USERS_FILE).read_text())
    except FileNotFoundError:
        return {}


def _save(users: dict, path: Path | None = None) -> None:
    path = path or USERS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(users, indent=2, sort_keys=True))
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def any_users(path: Path | None = None) -> bool:
    return bool(_load(path))


def add(username: str, password: str, path: Path | None = None) -> None:
    username = username.strip().lower()
    if not USERNAME.fullmatch(username):
        raise ValueError("Username: 2-32 characters, lowercase letters, digits, '.', '_' or '-'.")
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Password: at least {MIN_PASSWORD} characters.")
    salt = secrets.token_bytes(16)
    users = _load(path)
    users[username] = {"salt": base64.b64encode(salt).decode(),
                       "hash": base64.b64encode(_hash(password, salt)).decode(),
                       "created": time.strftime("%Y-%m-%d")}
    _save(users, path)


def remove(username: str, path: Path | None = None) -> bool:
    users = _load(path)
    if users.pop(username.strip().lower(), None) is None:
        return False
    _save(users, path)
    return True


def check(username: str, password: str, path: Path | None = None) -> str | None:
    """The username if the password is right, else None. Same work either way,
    so the time taken doesn't tell whether the username exists."""
    username = (username or "").strip().lower()
    record = _load(path).get(username)
    salt = base64.b64decode(record["salt"]) if record else b"\0" * 16
    expected = base64.b64decode(record["hash"]) if record else b"\0" * 32
    ok = hmac.compare_digest(_hash(password or "", salt), expected)
    return username if (record and ok) else None


def list_users(path: Path | None = None) -> list[tuple[str, str]]:
    """(username, date added), sorted by name."""
    return sorted((name, r.get("created", "")) for name, r in _load(path).items())


def is_admin(username: str | None) -> bool:
    """Admins (APP_ADMINS in .env, comma-separated) can add and remove accounts
    from the app. Set on the server only, so it can't be changed from the web."""
    admins = {a.strip().lower() for a in os.getenv("APP_ADMINS", "").split(",") if a.strip()}
    return bool(username) and username.lower() in admins and username in dict(list_users())


def new_password() -> str:
    """A random password to hand out: 16 characters, easy to copy."""
    return secrets.token_urlsafe(12)


# --- the "stay signed in" pass -------------------------------------------------

def _secret() -> bytes | None:
    s = os.getenv("APP_SESSION_SECRET", "").strip()
    return s.encode() if len(s) >= 32 else None


def make_pass(username: str, now: float | None = None) -> str | None:
    key = _secret()
    if not key:
        return None
    expiry = int((now or time.time()) + PASS_HOURS * 3600)
    body = f"{username}.{expiry}"
    return f"{body}.{hmac.new(key, body.encode(), hashlib.sha256).hexdigest()[:32]}"


def read_pass(token: str | None, path: Path | None = None, now: float | None = None) -> str | None:
    """The username if the pass is genuine, unexpired and the account still exists."""
    key = _secret()
    if not key or not token or token.count(".") < 2:
        return None
    body, _, sig = token.rpartition(".")
    username, _, expiry = body.rpartition(".")
    good = hmac.new(key, body.encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(sig, good) or not expiry.isdigit() or int(expiry) < (now or time.time()):
        return None
    return username if username in _load(path) else None


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] not in ("add", "remove", "list") or (argv[1] != "list" and len(argv) < 3):
        print(__doc__)
        return 2
    command = argv[1]
    if command == "list":
        for name, record in sorted(_load().items()):
            print(f"{name}  (added {record.get('created', '?')})")
        return 0
    if command == "remove":
        print("Removed." if remove(argv[2]) else "No such user.")
        return 0
    password = getpass.getpass(f"Password for {argv[2]} (at least {MIN_PASSWORD} characters): ")
    if password != getpass.getpass("Same password again: "):
        print("The passwords don't match.")
        return 1
    try:
        add(argv[2], password)
    except ValueError as e:
        print(e)
        return 1
    print(f"Added {argv[2].strip().lower()}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
