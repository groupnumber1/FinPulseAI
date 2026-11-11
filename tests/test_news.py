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


def _word_vectors(texts):
    """Stand-in for the embedding model: a unit bag-of-words vector, so texts
    share similarity only through shared words. No model download in tests."""
    import math, re, zlib
    vecs = []
    for t in texts:
        v = [0.0] * 512
        for w in re.findall(r"[a-z0-9]+", t.lower()):
            v[zlib.crc32(w.encode()) % 512] += 1   # not hash(): randomized per process
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        vecs.append([x / n for x in v])
    return vecs


_patch = mock.patch("extract.news.embed_texts", side_effect=_word_vectors)


def setUpModule():
    _patch.start()


def tearDownModule():
    _patch.stop()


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
    def test_every_ticker_has_three_searches_and_a_headline_name(self):
        for t in TICKERS:
            self.assertEqual(len(news.queries(t)), 3, t)
            self.assertTrue(news._headline_pattern(t), t)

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

    def test_copies_worded_differently_are_one_story(self):
        # Real Boeing headlines that share few words but report one event.
        results = [_result("Boeing to cut 5% of commercial jet workforce", "https://reuters.com/a"),
                   _result("Read the memo Boeing sent staff as it plans 2,500 job cuts", "https://businessinsider.com/b"),
                   _result("Boeing's 737 backlog grows after record order", "https://heraldnet.com/c")]
        same_event, other = [1.0, 0.0], [0.0, 1.0]
        with mock.patch("extract.news.embed_texts", return_value=[same_event, [0.9, 0.436], other]):
            titles = [r["title"] for r in news.build_news_rows("BA", results)]
        self.assertEqual(titles, ["Boeing to cut 5% of commercial jet workforce",
                                  "Boeing's 737 backlog grows after record order"])

    def test_templated_stock_blog_posts_are_dropped(self):
        self.assertEqual(news.build_news_rows("CCL", [
            _result("Carnival Corporation (CCL) Is a Trending Stock: Facts to Know Before Betting on It", "https://finance.yahoo.com/1"),
        ]), [])
        self.assertEqual(news.build_news_rows("DIS", [
            _result("Here's Why Walt Disney (DIS) Gained But Lagged the Market Today", "https://finance.yahoo.com/2"),
        ]), [])
        self.assertEqual(news.build_news_rows("TGT", [
            _result("Target Stock: Analyst Estimates & Ratings", "https://finance.yahoo.com/3"),
        ]), [])
        for ticker, title in (
            ("CVNA", "Carvana Co. (CVNA) Stock Forecasts"),
            ("BA", "Boeing Co (BCO1.F) Stock Earnings Call Transcripts - Yahoo Finance"),
            ("PTON", "Peloton Interactive Inc. stock underperforms Tuesday when compared to competitors"),
            ("V", "Are Wall Street Analysts Predicting Visa Stock Will Climb or Sink?"),
        ):
            self.assertEqual(news.build_news_rows(ticker, [_result(title, "https://finance.yahoo.com/4")]), [], title)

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
        body = post.call_args_list[0].kwargs["json"]       # no results: backups run too
        self.assertEqual(body["query"], "Visa payments news")
        self.assertEqual(body["topic"], "news")
        self.assertEqual(body["search_depth"], "basic")   # 1 credit
        self.assertEqual(body["include_domains"], news.NEWS_DOMAINS)

    def _run(self, *responses):
        """extract_news("CVNA") with Tavily answering `responses` in order."""
        replies = [mock.Mock(status_code=200, json=mock.Mock(return_value={"results": r})) for r in responses]
        with mock.patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}), \
                mock.patch("extract.news.requests.post", side_effect=replies) as post:
            rows = news.extract_news("CVNA")
        self.exact = [c.kwargs["json"]["exact_match"] for c in post.call_args_list]
        return rows, [c.kwargs["json"]["query"] for c in post.call_args_list]

    def test_enough_stories_from_the_first_search_means_one_credit(self):
        three = [_result(f"Carvana {t} update", f"https://reuters.com/{t}") for t in ("sales", "debt", "ceo")]
        rows, asked = self._run(three)
        self.assertEqual((len(rows), asked), (3, ["Carvana news"]))

    def test_backup_searches_run_until_enough_stories(self):
        off_topic = [_result("Toyota bets on tiny trucks", "https://nytimes.com/1")]
        one = [_result("Carvana sold a record 217,385 cars", "https://finance.yahoo.com/2")]
        two = [_result("Carvana sold a record 217,385 cars", "https://finance.yahoo.com/2"),  # same article again
               _result("Needham names Carvana top pick", "https://finance.yahoo.com/3"),
               _result("Can Carvana stock fall 40%?", "https://finance.yahoo.com/4")]
        rows, asked = self._run(off_topic, one, two)
        self.assertEqual(asked, ["Carvana news", '"Carvana" news', '"Carvana" earnings'])
        self.assertEqual(len(rows), 3)                       # pooled, and the repeat counted once
        self.assertEqual(rows[0]["search_query"], '"Carvana" news')

    def test_only_the_backups_use_exact_match(self):
        self._run([], [], [])
        self.assertEqual(self.exact, [False, True, True])

    def test_a_failed_backup_keeps_the_stories_already_found(self):
        two = [_result(f"Carvana {t} update", f"https://reuters.com/{t}") for t in ("sales", "debt")]
        replies = [mock.Mock(status_code=200, json=mock.Mock(return_value={"results": two})),
                   mock.Mock(status_code=432, text="plan limit")]
        with mock.patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}), \
                mock.patch("extract.news.requests.post", side_effect=replies):
            rows = news.extract_news("CVNA")
        self.assertEqual(len(rows), 2)

    def test_each_story_is_embedded_once_across_searches(self):
        three = [_result(f"Carvana {t} update", f"https://reuters.com/{t}") for t in ("sales", "debt", "ceo")]
        replies = [mock.Mock(status_code=200, json=mock.Mock(return_value={"results": three[:2]})),
                   mock.Mock(status_code=200, json=mock.Mock(return_value={"results": three}))]
        embedded = []
        with mock.patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}), \
                mock.patch("extract.news.requests.post", side_effect=replies), \
                mock.patch("extract.news.embed_texts", side_effect=lambda t: embedded.extend(t) or _word_vectors(t)):
            news.extract_news("CVNA")
        self.assertEqual(len(embedded), len(set(embedded)))

    def test_stops_after_the_backups_and_warns(self):
        with self.assertLogs("extract.news", level="WARNING") as logs:
            rows, asked = self._run([], [], [])
        self.assertEqual((rows, len(asked)), ([], 3))
        self.assertIn("no news stories after 3 searches", logs.output[0])

    def test_only_backups_quote_the_name(self):
        self.assertEqual(news.queries("TGT"), ["Target retailer news", '"Target Corporation" news',
                                               '"Target Corporation" earnings'])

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
