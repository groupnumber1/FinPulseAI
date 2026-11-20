"""Speech to text for the voice question, with Gradium (Phase 6, optional).

The browser records a WAV (st.audio_input); the server sends it to Gradium's
batch endpoint with the key from GRADIUM_API_KEY, so the key never reaches
the browser. Nothing is stored. The text goes back to the person to check and
edit before anything is sent to Claude.

    POST https://api.gradium.ai/api/speech/asr?json_config={"language":"en"}
    x-api-key: <key>, Content-Type: audio/wav, body = the WAV bytes
    -> NDJSON lines: {"type":"text","text":"...","start_s":..} ... {"type":"error",..}

Docs: https://docs.gradium.ai/api-reference/endpoint/stt-post
Cost: 3 credits per second of audio (Free plan: 45k credits a month).
"""
import io
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import wave

URL = "https://api.gradium.ai/api/speech/asr"
MAX_SECONDS = 60            # Gradium allows 300 s a session; a question needs far less
MAX_BYTES = 8_000_000       # ~60 s of 24 kHz 16-bit mono is ~2.9 MB
TIMEOUT_S = 60


class VoiceError(RuntimeError):
    """Something the person can act on ("too long", "couldn't hear anything")."""


def enabled() -> bool:
    return bool(os.getenv("GRADIUM_API_KEY", "").strip())


def seconds(wav: bytes) -> float:
    try:
        with wave.open(io.BytesIO(wav)) as w:
            return w.getnframes() / float(w.getframerate())
    except (wave.Error, EOFError, ZeroDivisionError) as e:
        raise VoiceError("That recording couldn't be read. Please record again.") from e


def text_from(ndjson: str) -> str:
    """Join the transcript pieces from Gradium's NDJSON reply, in order."""
    parts = []
    for line in ndjson.splitlines():
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if msg.get("type") == "error":
            raise VoiceError("The speech service had a problem. Please try again or type your question.")
        if msg.get("type") == "text" and msg.get("text"):
            parts.append(msg["text"].strip())
    return " ".join(p for p in parts if p).strip()


def _post(wav: bytes) -> str:
    query = urllib.parse.urlencode({"json_config": json.dumps({"language": "en"})})
    req = urllib.request.Request(f"{URL}?{query}", data=wav, method="POST",
                                 headers={"x-api-key": os.environ["GRADIUM_API_KEY"].strip(),
                                          "Content-Type": "audio/wav"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError) as e:
        # No detail to the page: it could contain the request or the key name.
        raise VoiceError("The speech service couldn't be reached. Please try again or type your question.") from e


def transcribe(wav: bytes, post=_post) -> str:
    if not enabled():
        raise VoiceError("Voice questions are not set up on this server.")
    if not wav or len(wav) > MAX_BYTES or seconds(wav) > MAX_SECONDS:
        raise VoiceError(f"Please keep the recording under {MAX_SECONDS} seconds.")
    text = text_from(post(wav))
    if not text:
        raise VoiceError("I couldn't hear a question in that recording. Please try again, a bit closer to the mic.")
    return text


def from_chat(text: str, audio: bytes | None, transcribe=transcribe) -> tuple[str | None, str | None, str | None]:
    """What the chat box sent -> (question to ask, text to put back in the box,
    message for the person). Typed text alone is a question. A recording is
    transcribed and put back in the box, after anything already typed, to be
    checked and sent with Enter: a recording alone never reaches Claude."""
    text = (text or "").strip()
    if audio is None:
        return (text or None), None, None
    try:
        heard = transcribe(audio)
    except VoiceError as e:
        return None, text or None, str(e)
    return None, f"{text} {heard}".strip(), None
