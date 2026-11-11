"""Tests for the company registry (src/extract/companies.py), which reads
dbt/seeds/company_reference.csv.

Run from the repo root:  uv run python -m unittest discover tests
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from extract import companies, news  # noqa: E402

HEADER = "ticker,display_name,sector,news_query,news_quoted_name,headline_names,news_exclude\n"


class Registry(unittest.TestCase):
    def load(self, rows: str):
        path = Path(tempfile.mkdtemp()) / "company_reference.csv"
        path.write_text(HEADER + rows)
        companies.companies.cache_clear()
        self.addCleanup(companies.companies.cache_clear)
        with mock.patch.object(companies, "REGISTRY", path):
            return companies.companies()

    def test_the_real_registry_loads_every_row(self):
        companies.companies.cache_clear()
        rows = companies.REGISTRY.read_text().strip().splitlines()[1:]
        self.assertEqual(len(companies.tickers()), len(rows))

    def test_a_new_company_needs_only_ticker_name_and_sector(self):
        with mock.patch.object(companies, "companies", return_value=self.load("NVDA,Nvidia,Information Technology,,,,\n")):
            self.assertEqual(news.queries("NVDA"), ["Nvidia news", '"Nvidia" news', '"Nvidia" earnings'])
            self.assertTrue(news._is_about("NVDA", "Nvidia beats estimates"))
            self.assertTrue(news._is_about("NVDA", "NVDA shares rise"))
            self.assertFalse(news._is_about("NVDA", "AMD beats estimates"))

    def test_short_tickers_are_not_headline_names(self):
        found = self.load("V,Visa,Financials,,,,\nAAPL,Apple,Information Technology,,,,\n")
        self.assertEqual(found["V"].headline_names, ("Visa",))
        self.assertEqual(found["AAPL"].headline_names, ("Apple", "AAPL"))

    def test_blank_headline_names_fall_back_to_the_name(self):
        found = self.load("W,Wayfair,Consumer Discretionary,,, | ,\n")
        self.assertEqual(found["W"].headline_names, ("Wayfair",))

    def test_overrides(self):
        dis = self.load("DIS,Walt Disney,Communication Services,,Disney,Disney,\n")["DIS"]
        self.assertEqual((dis.news_query, dis.news_quoted_name, dis.headline_names),
                         ("Walt Disney", "Disney", ("Disney", "DIS")))

    def test_bad_rows_fail_on_load(self):
        for rows in ("AAPL,Apple,IT,,,,\nAAPL,Apple again,IT,,,,\n",   # listed twice
                     "aapl!,Apple,IT,,,,\n",                            # not a ticker
                     "AAPL,,IT,,,,\n",                                  # no name
                     "AAPL,Apple,IT,,,,(unclosed\n",                    # broken pattern
                     "AAPL,Apple,,,,,\n",                               # no sector
                     ""):                                               # no companies
            with self.assertRaises(ValueError, msg=rows):
                self.load(rows)


if __name__ == "__main__":
    unittest.main()
