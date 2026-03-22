import os
import sys
import unittest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.models.stock_analyzer import StockAnalyzer
from app.models.data_sources import MockDataSource, FinancialDataManager


class TestMockDataSource(unittest.TestCase):
    """Tests for the MockDataSource fallback."""

    def setUp(self):
        self.source = MockDataSource()

    def test_stock_data_shape(self):
        data = self.source.get_stock_data("TEST", period="1mo")
        self.assertIsInstance(data, pd.DataFrame)
        self.assertGreater(len(data), 25)
        for col in ("Open", "High", "Low", "Close", "Volume"):
            self.assertIn(col, data.columns)

    def test_stock_data_3mo(self):
        data = self.source.get_stock_data("TEST", period="3mo")
        self.assertGreater(len(data), 80)

    def test_company_info_structure(self):
        info = self.source.get_company_info("XYZ")
        for key in ("name", "sector", "industry", "website", "description", "country", "employees"):
            self.assertIn(key, info)

    def test_news_returns_list(self):
        news = self.source.get_news("TEST")
        self.assertIsInstance(news, list)
        self.assertGreater(len(news), 0)
        for article in news:
            self.assertIn("title", article)
            self.assertIn("source", article)


class TestStockAnalyzer(unittest.TestCase):
    """Tests for StockAnalyzer using dummy / no API keys."""

    def setUp(self):
        self.analyzer = StockAnalyzer(
            news_api_key="test_news_api_key",
            openai_api_key="test_openai_api_key",
        )

    # ------------------------------------------------------------------
    # Mock AI analysis
    # ------------------------------------------------------------------

    def test_mock_ai_analysis_positive(self):
        news = [
            {"title": "Company XYZ reports record growth in Q2", "description": "Positive"},
            {"title": "Profits rise 20% for XYZ", "description": "More good news"},
        ]
        result = self.analyzer._mock_ai_analysis(news)
        self.assertIn("summary", result)
        self.assertIn("sentiment", result)
        self.assertIn("recommendation", result)
        self.assertIn("reasoning", result)
        self.assertEqual(result["sentiment"], "Positive")
        self.assertEqual(result["recommendation"], "Buy")

    def test_mock_ai_analysis_negative(self):
        news = [
            {"title": "XYZ reports declining sales and losses", "description": "Bad"},
            {"title": "Losses mount as risk grows for XYZ", "description": "Worse"},
        ]
        result = self.analyzer._mock_ai_analysis(news)
        self.assertEqual(result["sentiment"], "Negative")
        self.assertEqual(result["recommendation"], "Sell")

    def test_mock_ai_analysis_empty_news(self):
        result = self.analyzer.analyze_sentiment_with_ai([])
        self.assertEqual(result["sentiment"], "Neutral")
        self.assertEqual(result["recommendation"], "Hold")

    # ------------------------------------------------------------------
    # Technical indicators
    # ------------------------------------------------------------------

    def _make_price_df(self, n: int = 60, trend: float = 0.5) -> pd.DataFrame:
        """Generate a synthetic price DataFrame."""
        dates = pd.date_range(end=datetime.now(), periods=n, freq="D")
        closes = [150.0 + i * trend for i in range(n)]
        return pd.DataFrame({"Close": closes, "Volume": [1_000_000] * n}, index=dates)

    def test_technicals_sma20(self):
        df = self._make_price_df(30)
        t = self.analyzer._calculate_technicals(df)
        self.assertIn("sma20", t)
        expected = float(pd.Series(df["Close"]).rolling(20).mean().iloc[-1])
        self.assertAlmostEqual(t["sma20"], expected, places=1)

    def test_technicals_sma50_requires_50_rows(self):
        df_short = self._make_price_df(30)
        t_short = self.analyzer._calculate_technicals(df_short)
        self.assertNotIn("sma50", t_short)

        df_long = self._make_price_df(60)
        t_long = self.analyzer._calculate_technicals(df_long)
        self.assertIn("sma50", t_long)

    def test_technicals_rsi_range(self):
        df = self._make_price_df(60)
        t = self.analyzer._calculate_technicals(df)
        self.assertIn("rsi", t)
        self.assertGreaterEqual(t["rsi"], 0)
        self.assertLessEqual(t["rsi"], 100)

    def test_technicals_empty_dataframe(self):
        t = self.analyzer._calculate_technicals(pd.DataFrame())
        self.assertEqual(t, {})

    def test_technicals_series_included(self):
        df = self._make_price_df(60)
        t = self.analyzer._calculate_technicals(df)
        self.assertIn("sma20_series", t)
        self.assertIn("sma50_series", t)
        self.assertEqual(len(t["sma20_series"]), len(df))

    # ------------------------------------------------------------------
    # Company info
    # ------------------------------------------------------------------

    def test_get_company_name_known(self):
        name = self.analyzer.get_company_name("AAPL")
        self.assertEqual(name, "Apple Inc.")

    def test_get_company_name_unknown_returns_string(self):
        name = self.analyzer.get_company_name("UNKNOWNTICKER999")
        self.assertIsInstance(name, str)
        self.assertGreater(len(name), 0)


class TestFinancialDataManagerCaching(unittest.TestCase):
    """Verify TTL caching avoids redundant source calls."""

    def test_stock_data_cached(self):
        manager = FinancialDataManager()
        # Prime the cache via MockDataSource (real sources may be unavailable)
        data1 = manager.get_stock_data("AAPL", "1mo")
        # Second call must return the same object from cache (same id)
        data2 = manager.get_stock_data("AAPL", "1mo")
        self.assertIs(data1, data2)

    def test_company_info_cached(self):
        manager = FinancialDataManager()
        info1 = manager.get_company_info("MSFT")
        info2 = manager.get_company_info("MSFT")
        self.assertIs(info1, info2)

    def test_different_periods_cached_separately(self):
        manager = FinancialDataManager()
        d1mo = manager.get_stock_data("TSLA", "1mo")
        d3mo = manager.get_stock_data("TSLA", "3mo")
        self.assertIsNot(d1mo, d3mo)


if __name__ == "__main__":
    unittest.main()
