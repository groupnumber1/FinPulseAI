"""HTTP helper for SEC EDGAR requests.

Adapted from Assignment_02's download_pdfs.download_pdf() error handling, with
SEC-specific changes:
- Sends the declared SEC_EDGAR_USER_AGENT (SEC blocks spoofed/missing agents).
- Throttles to stay under SEC's 10 requests/sec limit.
- Retries 429/5xx responses with exponential backoff (honours Retry-After).

NOTE: the throttle is per-process. If you fan out with dynamic task mapping,
parallel tasks each get their own budget - cap concurrency (e.g. an Airflow
pool with ~2 slots, or max_active_tis_per_dag) so the combined rate stays < 10/s.
"""
import logging
import os
import threading
import time

import requests

logger = logging.getLogger(__name__)

MIN_INTERVAL_SECONDS = 0.12  # ~8 req/s, leaves headroom under SEC's 10 req/s
RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_RETRIES = 4
TIMEOUT_SECONDS = 30

_lock = threading.Lock()
_last_request_at = 0.0
_session: requests.Session | None = None


class SecRequestError(RuntimeError):
    """Raised when an SEC request fails after all retries."""


def _get_session() -> requests.Session:
    global _session
    if _session is None:
        user_agent = os.getenv("SEC_EDGAR_USER_AGENT")
        if not user_agent:
            raise SecRequestError(
                "SEC_EDGAR_USER_AGENT is not set - SEC requires a descriptive "
                "User-Agent with contact info, e.g. 'FilingPulse AI you@school.edu'."
            )
        _session = requests.Session()
        _session.headers.update({"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"})
    return _session


def _throttle() -> None:
    global _last_request_at
    with _lock:
        wait = MIN_INTERVAL_SECONDS - (time.monotonic() - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        _last_request_at = time.monotonic()


def _retry_delay(response: requests.Response | None, attempt: int) -> float:
    if response is not None:
        retry_after = response.headers.get("Retry-After", "")
        if retry_after.isdigit():
            return float(retry_after)
    return 2.0 ** attempt


def sec_get(url: str) -> requests.Response:
    """GET an SEC URL with throttling + retries. Raises SecRequestError on failure."""
    session = _get_session()
    last_error = None

    for attempt in range(MAX_RETRIES + 1):
        _throttle()
        response = None
        try:
            response = session.get(url, timeout=TIMEOUT_SECONDS)
            if response.status_code not in RETRY_STATUSES:
                response.raise_for_status()
                return response
            last_error = f"HTTP {response.status_code}"
        except requests.exceptions.HTTPError as e:
            # Non-retryable 4xx (e.g. 404 for a missing filing) - fail fast.
            raise SecRequestError(f"HTTP error fetching {url}: {e}") from e
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            last_error = f"{type(e).__name__}: {e}"
        except requests.exceptions.RequestException as e:
            raise SecRequestError(f"Request error fetching {url}: {e}") from e

        if attempt < MAX_RETRIES:
            delay = _retry_delay(response, attempt)
            logger.warning("SEC request failed (%s), retry %d/%d in %.1fs: %s",
                           last_error, attempt + 1, MAX_RETRIES, delay, url)
            time.sleep(delay)

    raise SecRequestError(f"Giving up on {url} after {MAX_RETRIES} retries ({last_error})")


def sec_get_json(url: str) -> dict:
    return sec_get(url).json()


def sec_get_text(url: str) -> str:
    return sec_get(url).text
