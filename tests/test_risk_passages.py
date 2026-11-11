"""Tests for the Item 1A passage splitter (src/extract/risk_passages.py).
No embedding model is loaded.

Run from the repo root:  uv run python -m unittest discover tests
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from extract import risk_passages as rp  # noqa: E402
from extract.sec_edgar import _html_to_text  # noqa: E402

BODY = "The company faces this risk because of many factors that could matter. " * 12  # ~860 chars


class HtmlToText(unittest.TestCase):
    def test_links_and_tagged_numbers_stay_inline(self):
        html = ('<p>See <a href="#n20">Note 20\u2014Legal Matters</a> in '
                '<span><ix:nonfraction>2024</ix:nonfraction></span> filings.</p>')
        self.assertEqual(_html_to_text(html).strip(), "See Note 20\u2014Legal Matters in 2024 filings.")

    def test_style_change_mid_word_does_not_split_the_word(self):
        self.assertEqual(_html_to_text('<p><b>RIS</b><b>K FACTORS</b></p>').strip(), "RISK FACTORS")

    def test_blocks_and_breaks_start_new_lines(self):
        lines = [l for l in _html_to_text("<div>Title</div><p>One<br>Two</p>").split("\n") if l]
        self.assertEqual(lines, ["Title", "One", "Two"])


class ExtractItem1A(unittest.TestCase):
    BODY = "Our business faces many risks that could matter to investors. " * 20

    def doc(self, *lines):
        return "".join(f"<p>{line}</p>" for line in lines)

    def test_item_1c_heading_ends_the_section_when_1b_is_missing(self):
        from extract.sec_edgar import _extract_item_1a
        text = _extract_item_1a(self.doc("Item 1A. Risk Factors", self.BODY,
                                         "Item 1C. Cybersecurity", "We have a security program."))
        self.assertIn("Our business faces", text)
        self.assertNotIn("security program", text)

    def test_a_cross_reference_to_item_1c_does_not_cut_the_section(self):
        from extract.sec_edgar import _extract_item_1a
        text = _extract_item_1a(self.doc(
            "Item 1A. Risk Factors", self.BODY,
            "See Part I, Item 1C, Cybersecurity, in this Annual Report for more information.",
            "Later risk factor text that must be kept. " * 20,
            "Item 1B. Unresolved Staff Comments", "None."))
        self.assertIn("Later risk factor text", text)
        self.assertNotIn("None.", text)


class SplitPassages(unittest.TestCase):
    def test_drops_page_noise(self):
        text = "\n".join(["Apple Inc. | 2026 Form 10-K | 5", "21", "Table of Contents", ".", "Real risk text here."])
        self.assertEqual(rp.split_passages(text), ["Real risk text here."])

    def test_drops_running_page_headers_that_repeat(self):
        header = "TARGET CORPORATION"
        text = "\n".join([header, "First risk.", BODY, header, "Second risk.", BODY, header, "Third risk."])
        passages = rp.split_passages(text)
        self.assertFalse(any(header in p for p in passages))
        self.assertTrue(any("Second risk." in p for p in passages))

    def test_keeps_a_short_line_that_appears_only_twice(self):
        text = "\n".join(["Supply chain risk.", BODY, "Supply chain risk.", BODY])
        self.assertEqual(sum(p.count("Supply chain risk.") for p in rp.split_passages(text)), 2)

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
