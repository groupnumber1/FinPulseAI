"""Tests for the news extractor (src/extract/news.py). Tavily is mocked; no
credits are used.

Run from the repo root:  uv run python -m unittest discover tests
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from extract import news  # noqa: E402
from extract.config import TICKERS  # noqa: E402
from validate import validation  # noqa: E402


def _result(title, url, date="Mon, 09 Nov 2026 14:00:00 GMT", score=0.7):
    return {"title": title, "url": url, "published_date": date, "content": "Snippet text.", "score": score}


# Real headlines from a first Tavily test (2026-11-11).
BOEING = [
    _result("Boeing to cut commercial airplane workforce by about 5% amid production setbacks - MyNorthwest",
            "https://mynorthwest.com/a"),
    _result("Boeing to cut 5% of commercial jet workforce amid production struggles | Reuters",
            "https://www.reuters.com/b"),
    _result("Boeing's 737 backlog grows after record order", "https://heraldnet.com/c"),
    _result("Boeing", "https://tavily.com/boeing", date=None),
]


class BuildRows(unittest.TestCase):
    def test_every_ticker_has_search_terms_and_a_headline_name(self):
        self.assertEqual(set(news.SEARCH_TERMS), set(TICKERS))
        self.assertEqual(set(news.HEADLINE_NAMES), set(TICKERS))

    def test_copies_of_one_story_are_kept_once(self):
        rows = news.build_news_rows("BA", BOEING)
        titles = [r["title"] for r in rows]
        self.assertEqual(len(titles), 2)
        self.assertTrue(titles[0].startswith("Boeing to cut commercial airplane"))
        self.assertIn("Boeing's 737 backlog grows after record order", titles)

    def test_results_without_a_date_url_or_title_are_dropped(self):
        rows = news.build_news_rows("BA", [
            BOEING[3],
            _result("No url", ""),
            _result("", "https://reuters.com/x"),
            _result("Plain http", "http://reuters.com/y"),
        ])
        self.assertEqual(rows, [])

    def test_headline_must_be_about_the_company(self):
        # Real off-topic results from the first test run.
        kept = news.build_news_rows("INTC", [
            _result("Iran seen as \"emerging\" space power in U.S. intel report - Axios", "https://axios.com/1"),
            _result("Intel Stock Has Gone Nowhere in 8 Years", "https://finance.yahoo.com/2"),
        ])
        self.assertEqual([r["title"] for r in kept], ["Intel Stock Has Gone Nowhere in 8 Years"])
        self.assertEqual(news.build_news_rows("CCL", [
            _result("FBI is investigating a possible homicide aboard a cruise ship", "https://apnews.com/3"),
        ]), [])

    def test_quote_pages_roundups_and_travel_visas_are_dropped(self):
        self.assertEqual(news.build_news_rows("V", [
            _result("Visa Inc. (V.N) | Stock Price & Latest News", "https://reuters.com/4"),
            _result("India Simplifies Visa Rules to Draw More Foreign Visitors", "https://bloomberg.com/5"),
        ]), [])
        self.assertEqual(news.build_news_rows("TGT", [
            _result("Market Open: November 9, 2026 - CNBC", "https://cnbc.com/6"),
            _result("Micron Has Lost Over 40% Since June. Where Does Its Price Target Stand?", "https://fortune.com/8"),
        ]), [])

    def test_markup_is_stripped_from_titles(self):
        row = news.build_news_rows("AAPL", [
            _result("Apple Stock: iPhone Duo Could Kick Off a ‘New Decade’<!-- --> - Barron's", "https://barrons.com/7"),
        ])[0]
        self.assertEqual(row["title"], "Apple Stock: iPhone Duo Could Kick Off a ‘New Decade’ - Barron's")

    def test_row_fields(self):
        row = news.build_news_rows("BA", BOEING[1:2])[0]
        self.assertEqual(row["ticker"], "BA")
        self.assertEqual(row["source"], "reuters.com")
        self.assertEqual(row["published_at"], "2026-11-09T14:00:00+00:00")
        self.assertEqual(row["source_url"], row["url"])
        self.assertIn("content_hash", row)

    def test_keeps_at_most_stories_kept(self):
        topics = ["layoffs", "earnings", "lawsuit", "recall", "merger", "strike",
                  "dividend", "guidance", "hiring", "patent", "outage", "tariffs"]
        many = [_result(f"Boeing {t} update", f"https://reuters.com/{t}") for t in topics]
        self.assertEqual(len(news.build_news_rows("BA", many)), news.STORIES_KEPT)


class Search(unittest.TestCase):
    def test_missing_key_fails_before_any_request(self):
        with mock.patch.dict(os.environ, {"TAVILY_API_KEY": ""}), \
                mock.patch("extract.news.requests.post") as post:
            with self.assertRaises(news.NewsRequestError):
                news.extract_news("BA")
        post.assert_not_called()

    def test_request_is_news_topic_restricted_to_outlets(self):
        resp = mock.Mock(status_code=200, json=mock.Mock(return_value={"results": []}))
        with mock.patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}), \
                mock.patch("extract.news.requests.post", return_value=resp) as post:
            news.extract_news("v")
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["query"], "Visa payments news")
        self.assertEqual(body["topic"], "news")
        self.assertEqual(body["search_depth"], "basic")   # 1 credit
        self.assertEqual(body["include_domains"], news.NEWS_DOMAINS)

    def test_plan_limit_is_not_retried(self):
        resp = mock.Mock(status_code=432, text="plan limit")
        with mock.patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}), \
                mock.patch("extract.news.requests.post", return_value=resp) as post:
            with self.assertRaises(news.NewsRequestError):
                news.extract_news("BA")
        self.assertEqual(post.call_count, 1)


class Validate(unittest.TestCase):
    def _csv(self, rows):
        import pandas as pd
        path = Path(tempfile.mkdtemp()) / "news.csv"
        pd.DataFrame(rows).to_csv(path, index=False)
        return str(path)

    def test_no_news_is_a_warning_not_an_error(self):
        self.assertTrue(validation.validate_news(None, "BA").empty)

    def test_good_rows_pass(self):
        rows = news.build_news_rows("BA", BOEING)
        self.assertEqual(len(validation.validate_news(self._csv(rows), "BA")), 2)

    def test_duplicate_url_fails(self):
        row = news.build_news_rows("BA", BOEING[1:2])[0]
        with self.assertRaises(validation.ValidationError):
            validation.validate_news(self._csv([row, row]), "BA")


if __name__ == "__main__":
    unittest.main()
