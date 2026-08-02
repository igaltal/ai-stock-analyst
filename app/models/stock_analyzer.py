"""
Stock analysis orchestration.

Fetches real market data, runs the quantitative intelligence engine, and
optionally layers an OpenAI-written narrative on top. Without an OpenAI key the
analyzer still produces a full, data-grounded written summary.
"""

from __future__ import annotations

import json
import logging

import pandas as pd

from app.models import intelligence as intel
from app.models.data_sources import FinancialDataManager

logger = logging.getLogger(__name__)


class StockAnalyzer:
    """Coordinates data collection, scoring, and narrative generation."""

    def __init__(
        self,
        news_api_key: str = "",
        openai_api_key: str = "",
        alpha_vantage_api_key: str | None = None,
    ) -> None:
        self.openai_api_key = openai_api_key
        self._openai_client = None
        if openai_api_key and openai_api_key != "your_openai_api_key_here":
            try:
                from openai import OpenAI

                self._openai_client = OpenAI(api_key=openai_api_key)
            except Exception as exc:  # noqa: BLE001
                logger.warning("OpenAI client init failed: %s", exc)

        self.data_manager = FinancialDataManager(
            news_api_key=news_api_key,
            alpha_vantage_api_key=alpha_vantage_api_key,
        )

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    def analyze(self, ticker: str, period: str = "6mo") -> dict:
        ticker = ticker.upper()
        logger.info("Analyzing %s", ticker)

        company_info = self.data_manager.get_company_info(ticker)
        company_name = company_info.get("name") or ticker
        stock_data = self.data_manager.get_stock_data(ticker, period)
        articles = self.data_manager.get_news(ticker, company_name)
        calendar_events = self.data_manager.get_calendar_events(ticker)

        synthetic = bool(stock_data.attrs.get("synthetic"))

        # Quantitative engine.
        tech = intel.compute_technicals(stock_data)
        sent_score, sent_label, sent_counts = intel.score_news(articles)
        signals = intel._score_signals(tech, sent_score, sent_label)
        recommendation = intel.build_recommendation(signals)
        forecast = intel.build_forecast(tech)
        timeline = intel.build_timeline(stock_data, calendar_events, articles)

        # Narrative (OpenAI if available, otherwise a data-driven writer).
        narrative = self._narrative(
            ticker, company_name, recommendation, signals, forecast, sent_label, articles
        )

        # Chart series.
        price_data, volume_data = self._series(stock_data)

        current_price = tech.get("last_price")
        price_change = price_change_pct = None
        closes = intel._closes(stock_data)
        if len(closes) > 1:
            price_change = round(float(closes.iloc[-1] - closes.iloc[0]), 2)
            price_change_pct = round(float(price_change / closes.iloc[0] * 100), 2)

        analysis = {
            "sentiment": sent_label,
            "sentiment_score": sent_score,
            "sentiment_counts": sent_counts,
            "recommendation": recommendation["action"],
            "rating": recommendation["recommendation"],
            "confidence": recommendation["confidence"],
            "composite": recommendation["composite"],
            "agreement": recommendation["agreement"],
            "probabilities": recommendation["probabilities"],
            "summary": narrative["summary"],
            "reasoning": narrative["reasoning"],
        }

        return {
            "ticker": ticker,
            "company_name": company_name,
            "current_price": current_price,
            "price_change": price_change,
            "price_change_pct": price_change_pct,
            "data_quality": "synthetic" if synthetic else "live",
            "analysis": analysis,
            "company_info": company_info,
            "news": articles[:8],
            "signals": signals,
            "forecast": forecast,
            "timeline": timeline,
            "calendar_events": calendar_events,
            "price_data": price_data,
            "volume_data": volume_data,
            "technicals": {
                k: tech[k] for k in ("rsi", "sma20", "sma50", "macd_hist",
                                     "volatility_annual", "week52_pos", "mom_20d")
                if k in tech
            },
            "sma20_series": tech.get("sma20_series", []),
            "sma50_series": tech.get("sma50_series", []),
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _series(df: pd.DataFrame) -> tuple[list[dict], list[dict]]:
        price_data: list[dict] = []
        volume_data: list[dict] = []
        for date, row in df.iterrows():
            d = date.strftime("%Y-%m-%d")
            price_data.append({"date": d, "close": round(float(row["Close"]), 2)})
            if "Volume" in row and not pd.isna(row["Volume"]):
                volume_data.append({"date": d, "volume": int(row["Volume"])})
        return price_data, volume_data

    def _narrative(
        self, ticker, company_name, rec, signals, forecast, sent_label, articles
    ) -> dict:
        if self._openai_client is not None:
            ai = self._openai_narrative(ticker, company_name, rec, signals, forecast, articles)
            if ai:
                return ai
        return self._local_narrative(company_name, rec, signals, forecast, sent_label)

    def _openai_narrative(self, ticker, company_name, rec, signals, forecast, articles) -> dict | None:
        try:
            sig_lines = "\n".join(
                f"- {s['name']}: {s['value']} ({s['verdict']})" for s in signals
            )
            headlines = "\n".join(f"- {a['title']}" for a in articles[:5])
            fc = (
                f"{forecast['projected_move_pct']:+.1f}% over ~1 month "
                f"(range {forecast['low']}–{forecast['high']})"
                if forecast else "n/a"
            )
            prompt = (
                f"You are a senior equity analyst. Company: {company_name} ({ticker}).\n"
                f"Quant rating: {rec['recommendation']} — confidence {rec['confidence']}%, "
                f"signal agreement {rec['agreement']}%.\n"
                f"Signal matrix:\n{sig_lines}\n\nForecast: {fc}\n\n"
                f"Recent headlines:\n{headlines}\n\n"
                "Write JSON with keys 'summary' (3 sentences on the current picture) and "
                "'reasoning' (3 sentences justifying the rating from the signals). "
                "Return ONLY the JSON object."
            )
            resp = self._openai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "Respond with valid JSON only."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.4,
                max_tokens=400,
            )
            raw = resp.choices[0].message.content.strip()
            start, end = raw.find("{"), raw.rfind("}") + 1
            if start != -1 and end > start:
                data = json.loads(raw[start:end])
                if "summary" in data and "reasoning" in data:
                    return data
        except Exception as exc:  # noqa: BLE001
            logger.warning("OpenAI narrative failed: %s", exc)
        return None

    @staticmethod
    def _local_narrative(company_name, rec, signals, forecast, sent_label) -> dict:
        bullish = [s["name"] for s in signals if s["verdict"] == "Bullish"]
        bearish = [s["name"] for s in signals if s["verdict"] == "Bearish"]

        summary = (
            f"{company_name} currently scores a {rec['recommendation']} rating with "
            f"{rec['confidence']}% model confidence and {rec['agreement']}% signal agreement. "
            f"News flow reads {sent_label.lower()}, and the composite of technical and "
            f"sentiment factors sits at {rec['composite']:+.2f} on a -1 to +1 scale."
        )
        if forecast:
            summary += (
                f" The engine projects a {forecast['projected_move_pct']:+.1f}% move over the "
                f"next ~4 weeks, with a modelled range of ${forecast['low']}–${forecast['high']}."
            )

        parts = []
        if bullish:
            parts.append("Supporting the case: " + ", ".join(bullish) + ".")
        if bearish:
            parts.append("Weighing against it: " + ", ".join(bearish) + ".")
        parts.append(
            f"On balance the probability distribution is "
            f"Buy {rec['probabilities']['Buy']}% / "
            f"Hold {rec['probabilities']['Hold']}% / "
            f"Sell {rec['probabilities']['Sell']}%."
        )
        return {"summary": summary, "reasoning": " ".join(parts)}
