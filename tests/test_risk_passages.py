"""Tests for the Item 1A passage splitter (src/extract/risk_passages.py).
No embedding model is loaded.

Run from the repo root:  uv run python -m unittest discover tests
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from extract import risk_passages as rp  # noqa: E402

BODY = "The company faces this risk because of many factors that could matter. " * 12  # ~860 chars


class SplitPassages(unittest.TestCase):
    def test_drops_page_noise(self):
        text = "\n".join(["Apple Inc. | 2026 Form 10-K | 5", "21", "Table of Contents", ".", "Real risk text here."])
        self.assertEqual(rp.split_passages(text), ["Real risk text here."])

    def test_each_risk_title_starts_a_passage_with_its_explanation(self):
        text = "\n".join(["Fuel prices could rise.", BODY, "We depend on suppliers.", BODY])
        passages = rp.split_passages(text)
        self.assertEqual(len(passages), 2)
        self.assertTrue(passages[0].startswith("Fuel prices could rise."))
        self.assertTrue(passages[1].startswith("We depend on suppliers."))

    def test_no_passage_exceeds_max_chars(self):
        long_paragraph = "One very long sentence about risk " * 200   # no sentence breaks
        text = "\n".join(["Title.", long_paragraph, BODY * 3])
        self.assertTrue(all(len(p) <= rp.MAX_CHARS for p in rp.split_passages(text)))

    def test_short_paragraphs_are_packed_together(self):
        text = "\n".join(f"Short point number {i}." for i in range(5))
        self.assertEqual(len(rp.split_passages(text)), 1)

    def test_empty_text_gives_no_passages(self):
        self.assertEqual(rp.split_passages(""), [])


if __name__ == "__main__":
    unittest.main()
