import os
import sys
import unittest
from datetime import datetime

import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.models import intelligence as intel
from app.models.data_sources import FinancialDataManager, MockDataSource
from app.models.news_scraper import tag_sentiment


def make_price_df(n: int = 60, trend: float = 0.5) -> pd.DataFrame:
    dates = pd.date_range(end=datetime.now(), periods=n, freq="D")
    closes = [150.0 + i * trend for i in range(n)]
    return pd.DataFrame({"Close": closes, "Volume": [1_000_000] * n}, index=dates)


class TestMockDataSource(unittest.TestCase):
    def setUp(self):
        self.source = MockDataSource()

    def test_stock_data_shape(self):
        data = self.source.get_stock_data("TEST", period="1mo")
        self.assertIsInstance(data, pd.DataFrame)
        self.assertGreater(len(data), 25)
        for col in ("Open", "High", "Low", "Close", "Volume"):
            self.assertIn(col, data.columns)

    def test_company_info_structure(self):
        info = self.source.get_company_info("XYZ")
        for key in ("name", "sector", "industry", "website", "description", "country", "employees"):
            self.assertIn(key, info)

    def test_calendar_events(self):
        events = self.source.get_calendar_events("TEST")
        self.assertIsInstance(events, list)
        self.assertGreater(len(events), 0)
        for ev in events:
            self.assertIn("date", ev)
            self.assertIn("label", ev)


class TestSentimentTagging(unittest.TestCase):
    def test_positive(self):
        self.assertEqual(tag_sentiment("Stock surges to record high on strong profit"), "Positive")

    def test_negative(self):
        self.assertEqual(tag_sentiment("Shares plunge as company misses on weak sales"), "Negative")

    def test_neutral(self):
        self.assertEqual(tag_sentiment("Company to host annual shareholder meeting"), "Neutral")


class TestTechnicals(unittest.TestCase):
    def test_sma_and_rsi(self):
        t = intel.compute_technicals(make_price_df(60))
        self.assertIn("sma20", t)
        self.assertIn("sma50", t)
        self.assertIn("rsi", t)
        self.assertGreaterEqual(t["rsi"], 0)
        self.assertLessEqual(t["rsi"], 100)

    def test_sma50_requires_50_rows(self):
        self.assertNotIn("sma50", intel.compute_technicals(make_price_df(30)))
        self.assertIn("sma50", intel.compute_technicals(make_price_df(60)))

    def test_empty_dataframe(self):
        t = intel.compute_technicals(pd.DataFrame({"Close": []}))
        self.assertEqual(t.get("n"), 0)

    def test_series_length(self):
        t = intel.compute_technicals(make_price_df(60))
        self.assertEqual(len(t["sma20_series"]), 60)


class TestNewsScoring(unittest.TestCase):
    def test_score_bounds_and_counts(self):
        articles = [
            {"sentiment": "Positive"}, {"sentiment": "Positive"},
            {"sentiment": "Negative"}, {"sentiment": "Neutral"},
        ]
        score, label, counts = intel.score_news(articles)
        self.assertTrue(-1.0 <= score <= 1.0)
        self.assertEqual(counts["Positive"], 2)
        self.assertIn(label, ("Positive", "Negative", "Neutral"))

    def test_empty(self):
        score, label, counts = intel.score_news([])
        self.assertEqual(score, 0.0)
        self.assertEqual(label, "Neutral")


class TestRecommendation(unittest.TestCase):
    def _rec(self, df, sentiment=0.0, label="Neutral"):
        tech = intel.compute_technicals(df)
        signals = intel._score_signals(tech, sentiment, label)
        return intel.build_recommendation(signals)

    def test_probabilities_sum_to_100(self):
        rec = self._rec(make_price_df(60, trend=0.8), sentiment=0.5, label="Positive")
        self.assertEqual(sum(rec["probabilities"].values()), 100)

    def test_confidence_bounds(self):
        rec = self._rec(make_price_df(60))
        self.assertTrue(0 <= rec["confidence"] <= 100)

    def test_uptrend_is_bullish(self):
        rec = self._rec(make_price_df(60, trend=1.2), sentiment=0.6, label="Positive")
        self.assertGreaterEqual(rec["composite"], 0)
        self.assertIn(rec["action"], ("Buy", "Hold"))

    def test_downtrend_is_bearish(self):
        rec = self._rec(make_price_df(60, trend=-1.2), sentiment=-0.6, label="Negative")
        self.assertLessEqual(rec["composite"], 0)


class TestForecast(unittest.TestCase):
    def test_forecast_structure(self):
        tech = intel.compute_technicals(make_price_df(60, trend=0.8))
        fc = intel.build_forecast(tech)
        self.assertIsNotNone(fc)
        for key in ("projected_move_pct", "target_price", "low", "high", "band_pct"):
            self.assertIn(key, fc)
        self.assertLessEqual(fc["low"], fc["high"])


class TestTimeline(unittest.TestCase):
    def test_timeline_merges_events(self):
        df = make_price_df(60, trend=0.8)
        calendar = [{"type": "earnings", "label": "Earnings Report",
                     "date": "2099-01-01", "detail": ""}]
        articles = [{"title": "Test headline", "publishedAt": "2024-01-01 10:00"}]
        tl = intel.build_timeline(df, calendar, articles)
        self.assertTrue(any(e["when"] == "future" for e in tl))


class TestFinancialDataManagerCaching(unittest.TestCase):
    def test_stock_data_cached(self):
        manager = FinancialDataManager()
        d1 = manager.get_stock_data("AAPL", "1mo")
        d2 = manager.get_stock_data("AAPL", "1mo")
        self.assertIs(d1, d2)

    def test_company_info_cached(self):
        manager = FinancialDataManager()
        i1 = manager.get_company_info("MSFT")
        i2 = manager.get_company_info("MSFT")
        self.assertIs(i1, i2)

    def test_different_periods_cached_separately(self):
        manager = FinancialDataManager()
        d1 = manager.get_stock_data("TSLA", "1mo")
        d2 = manager.get_stock_data("TSLA", "3mo")
        self.assertIsNot(d1, d2)


if __name__ == "__main__":
    unittest.main()
