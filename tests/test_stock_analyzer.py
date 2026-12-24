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


class TestQuant(unittest.TestCase):
    def _df(self, n=252, mu=0.0008, sig=0.02, base=100.0, seed=1):
        import numpy as np
        rng = np.random.default_rng(seed)
        dates = pd.date_range(end="2025-01-01", periods=n, freq="D")
        p = base * np.exp(np.cumsum(rng.normal(mu, sig, n)))
        return pd.DataFrame({"Open": p, "High": p * 1.01, "Low": p * 0.99,
                             "Close": p, "Volume": rng.integers(1_000_000, 5_000_000, n)},
                            index=dates)

    def test_indicators(self):
        from app.models import quant
        df = self._df()
        self.assertIn("pct_b", quant.bollinger(df["Close"]))
        self.assertIn("atr", quant.atr(df))
        self.assertIn("k", quant.stochastic(df))
        self.assertIn("adx", quant.adx(df))
        self.assertIn("obv_slope_norm", quant.obv(df))

    def test_risk_metrics(self):
        from app.models import quant
        risk = quant.compute_risk(self._df(seed=2), self._df(mu=0.0004, sig=0.011, base=400, seed=3))
        for key in ("ann_return", "ann_volatility", "sharpe", "sortino",
                    "max_drawdown", "var_95", "beta", "correlation"):
            self.assertIn(key, risk)
        self.assertLessEqual(risk["max_drawdown"], 0)

    def test_monte_carlo_deterministic_and_bounded(self):
        from app.models import quant
        df = self._df()
        risk = quant.compute_risk(df)
        mc1 = quant.monte_carlo(df["Close"].iloc[-1], risk["mu_daily"], risk["sigma_daily"], seed_key="X")
        mc2 = quant.monte_carlo(df["Close"].iloc[-1], risk["mu_daily"], risk["sigma_daily"], seed_key="X")
        self.assertEqual(mc1["prob_up"], mc2["prob_up"])
        self.assertEqual(mc1["p50"], mc2["p50"])
        self.assertTrue(0 <= mc1["prob_up"] <= 100)
        self.assertLessEqual(mc1["p5"], mc1["p50"])
        self.assertLessEqual(mc1["p50"], mc1["p95"])
        self.assertEqual(len(mc1["bands"][50]), mc1["horizon"] + 1)


class TestPillarsAndThesis(unittest.TestCase):
    def test_pillars_and_recommendation(self):
        df = make_price_df(252, trend=0.6)
        df.attrs["meta"] = {"fiftyTwoWeekLow": float(df["Close"].min()),
                            "fiftyTwoWeekHigh": float(df["Close"].max())}
        tech = intel.compute_technicals(df)
        signals = intel._score_signals(tech, 0.3, "Positive")
        rec = intel.build_recommendation(signals)
        self.assertIn("pillars", rec)
        self.assertTrue(len(rec["pillars"]) >= 3)
        self.assertEqual(sum(rec["probabilities"].values()), 100)
        # Confidence must equal the recommended action's probability.
        self.assertEqual(rec["confidence"], rec["probabilities"][rec["action"]])

    def test_normalise_analyst(self):
        a = intel.normalise_analyst(
            {"target_mean": 150, "rec_mean": 2.0, "rec_key": "buy", "n_analysts": 20,
             "forward_pe": 22, "peg": 1.2, "profit_margins": 0.2}, 120)
        self.assertAlmostEqual(a["upside_pct"], 25.0, places=1)
        self.assertGreater(a["rec_score"], 0)
        self.assertIn("fundamentals", a)

    def test_thesis_structure(self):
        from app.models import quant
        df = make_price_df(252, trend=0.6)
        df.attrs["meta"] = {"fiftyTwoWeekLow": float(df["Close"].min()),
                            "fiftyTwoWeekHigh": float(df["Close"].max())}
        tech = intel.compute_technicals(df)
        risk = quant.compute_risk(df)
        mc = quant.monte_carlo(tech["last_price"], risk["mu_daily"], risk["sigma_daily"], seed_key="T")
        signals = intel._score_signals(tech, 0.2, "Positive")
        rec = intel.build_recommendation(signals)
        thesis = intel.build_thesis(tech, risk, mc, {}, None, "Positive", rec["pillars"])
        self.assertIn("bull", thesis)
        self.assertIn("bear", thesis)
        self.assertIn("risk", thesis)
        self.assertIn(thesis["risk"]["label"], ("Low", "Moderate", "High", "Very High"))


class TestClaudeReasoner(unittest.TestCase):
    def _ctx(self):
        return {
            "ticker": "NVDA", "company_name": "NVIDIA Corporation", "current_price": 140.8,
            "recommendation": {"recommendation": "Sell", "action": "Sell", "confidence": 44,
                               "composite": -0.22, "pillars": [{"name": "Trend", "score": -0.1}]},
            "risk": {"sharpe": -0.63, "beta": 2.44}, "monte_carlo": {"prob_up": 41},
            "analyst": {"target_mean": 180, "upside_pct": 28}, "market_context": {"regime": "Risk-Off"},
            "thesis": {"bull": ["upside"], "bear": ["drawdown"], "risk": {"label": "Very High"}},
            "sentiment_label": "Neutral",
        }

    def test_disabled_without_key(self):
        import os
        from app.models.claude_reasoner import ClaudeReasoner
        saved = {k: os.environ.pop(k, None) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
        try:
            self.assertIsNone(ClaudeReasoner().reason(self._ctx()))
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v

    def test_extract_json(self):
        from app.models.claude_reasoner import ClaudeReasoner
        self.assertIsNone(ClaudeReasoner._extract_json("no json here"))
        self.assertEqual(ClaudeReasoner._extract_json('prefix {"a": 1} suffix')["a"], 1)

    def test_parses_stubbed_response(self):
        from app.models.claude_reasoner import ClaudeReasoner

        class _Block:
            type = "text"
            text = '{"stance":"Cautious","verdict":"Avoid.","narrative":"Risk too high."}'

        class _Resp:
            stop_reason = "end_turn"; model = "claude-opus-5-6"; content = [_Block()]

        class _Client:
            class messages:
                @staticmethod
                def create(**_):
                    return _Resp()

            def with_options(self, **_):
                return self

        r = ClaudeReasoner()
        r._client = _Client()
        out = r.reason(self._ctx())
        self.assertEqual(out["stance"], "Cautious")
        self.assertEqual(out["verdict"], "Avoid.")
        self.assertEqual(out["model"], "claude-opus-5-6")

    def test_refusal_returns_none(self):
        from app.models.claude_reasoner import ClaudeReasoner

        class _Resp:
            stop_reason = "refusal"; model = "claude-opus-5-6"; content = []

        class _Client:
            class messages:
                @staticmethod
                def create(**_):
                    return _Resp()

            def with_options(self, **_):
                return self

        r = ClaudeReasoner()
        r._client = _Client()
        self.assertIsNone(r.reason(self._ctx()))


if __name__ == "__main__":
    unittest.main()
