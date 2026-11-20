"""Tests for the voice question (src/agents/voice.py). No network: Gradium's
reply is a fixed NDJSON string.

Run from the repo root:  uv run python -m unittest discover tests
"""
import io
import json
import os
import sys
import unittest
import wave
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agents import voice  # noqa: E402


def wav(seconds: float, rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))
    return buf.getvalue()


def reply(*lines: dict) -> str:
    return "\n".join(json.dumps(line) for line in lines) + "\n"


HEARD = reply({"type": "ready", "sample_rate": 24000},
              {"type": "step", "vad": []},
              {"type": "text", "text": "Is Boeing", "start_s": 0.4, "stream_id": 0},
              {"type": "text", "text": "financially healthy?", "start_s": 1.1, "stream_id": 0},
              {"type": "end_text", "stop_s": 2.3, "stream_id": 0})


class Transcribe(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {"GRADIUM_API_KEY": "test-key"})
        p.start()
        self.addCleanup(p.stop)

    def test_joins_the_text_pieces_in_order(self):
        sent = []
        text = voice.transcribe(wav(2), post=lambda b: sent.append(b) or HEARD)
        self.assertEqual(text, "Is Boeing financially healthy?")
        self.assertEqual(len(sent), 1)

    def test_long_recording_is_refused_before_any_call(self):
        post = mock.Mock()
        with self.assertRaisesRegex(voice.VoiceError, "under 60 seconds"):
            voice.transcribe(wav(61), post=post)
        post.assert_not_called()

    def test_silence_and_service_errors_become_plain_messages(self):
        with self.assertRaisesRegex(voice.VoiceError, "couldn't hear"):
            voice.transcribe(wav(1), post=lambda b: reply({"type": "ready"}, {"type": "end_text"}))
        with self.assertRaisesRegex(voice.VoiceError, "had a problem"):
            voice.transcribe(wav(1), post=lambda b: reply({"type": "error", "message": "internal detail"}))

    def test_garbage_audio_is_refused(self):
        with self.assertRaisesRegex(voice.VoiceError, "couldn't be read"):
            voice.transcribe(b"not a wav file", post=mock.Mock())

    def test_off_without_a_key(self):
        with mock.patch.dict(os.environ, {"GRADIUM_API_KEY": " "}):
            self.assertFalse(voice.enabled())
            with self.assertRaisesRegex(voice.VoiceError, "not set up"):
                voice.transcribe(wav(1), post=mock.Mock())


class FromChat(unittest.TestCase):
    def test_typed_text_is_the_question(self):
        self.assertEqual(voice.from_chat("  Is Costco healthy? ", None), ("Is Costco healthy?", None, None))
        self.assertEqual(voice.from_chat("   ", None), (None, None, None))

    def test_a_recording_goes_back_into_the_box_never_straight_to_claude(self):
        heard = lambda b: "is Wayfair healthy"
        self.assertEqual(voice.from_chat("", b"wav", transcribe=heard), (None, "is Wayfair healthy", None))
        self.assertEqual(voice.from_chat("Quick one:", b"wav", transcribe=heard),
                         (None, "Quick one: is Wayfair healthy", None))     # typed text is kept

    def test_a_failed_recording_keeps_what_was_typed(self):
        def fail(b):
            raise voice.VoiceError("I couldn't hear a question in that recording.")
        self.assertEqual(voice.from_chat("Apple", b"wav", transcribe=fail),
                         (None, "Apple", "I couldn't hear a question in that recording."))


if __name__ == "__main__":
    unittest.main()
