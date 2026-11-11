"""Tests for the price extractor (src/extract/market_data.py). yfinance is
mocked; no network.

Run from the repo root:  uv run python -m unittest discover tests
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from extract import market_data  # noqa: E402


class IncompleteBars(unittest.TestCase):
    def test_a_bar_without_volume_is_dropped_not_fatal(self):
        idx = pd.to_datetime(["2026-11-05", "2026-11-06", "2026-11-09"]).tz_localize("America/New_York")
        history = pd.DataFrame({"Open": [10, 11, 12], "High": [10, 11, 12], "Low": [10, 11, 12],
                                "Close": [10, 11, 12], "Adj Close": [10, 11, 12],
                                "Volume": [100, float("nan"), 300]}, index=idx)
        with mock.patch.object(market_data.yf, "Ticker") as ticker, \
                mock.patch.object(market_data, "_last_complete_trade_date", return_value=idx[-1].date()):
            ticker.return_value.history.return_value = history
            with self.assertLogs("extract.market_data", level="WARNING") as logs:
                rows = market_data.extract_prices("AAPL", 30)
        self.assertEqual([r["trade_date"] for r in rows], ["2026-11-05", "2026-11-09"])
        self.assertIn("2026-11-06", logs.output[0])


if __name__ == "__main__":
    unittest.main()
