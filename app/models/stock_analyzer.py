import logging
import json
import pandas as pd
import numpy as np
from openai import OpenAI
from app.models.data_sources import FinancialDataManager

logger = logging.getLogger(__name__)


class StockAnalyzer:
    """Analyzes stocks using AI sentiment analysis and technical indicators."""

    def __init__(
        self,
        news_api_key: str,
        openai_api_key: str,
        alpha_vantage_api_key: str | None = None,
    ) -> None:
        self.openai_api_key = openai_api_key
        self._openai_client: OpenAI | None = None
        if openai_api_key and openai_api_key != "your_openai_api_key_here":
            self._openai_client = OpenAI(api_key=openai_api_key)

        self.data_manager = FinancialDataManager(
            news_api_key=news_api_key,
            alpha_vantage_api_key=alpha_vantage_api_key,
        )

    # ------------------------------------------------------------------
    # Data fetching
    # ------------------------------------------------------------------

    def fetch_stock_data(self, ticker: str, period: str = "1mo") -> pd.DataFrame:
        return self.data_manager.get_stock_data(ticker, period)

    def fetch_news(
        self, ticker: str, company_name: str | None = None, days: int = 7
    ) -> list[dict]:
        return self.data_manager.get_news(ticker, company_name, days)

    def get_company_name(self, ticker: str) -> str:
        return self.data_manager.get_company_info(ticker)["name"]

    def get_company_info(self, ticker: str) -> dict:
        return self.data_manager.get_company_info(ticker)

    def _calculate_technicals(self, stock_data: pd.DataFrame) -> dict:
        """Return RSI-14, SMA-20, and SMA-50 from price data."""
        if stock_data.empty:
            return {}

        closes = stock_data["Close"]
        if isinstance(closes, pd.DataFrame):
            closes = closes.iloc[:, 0]
        closes = closes.dropna()

        technicals: dict = {}

        if len(closes) >= 20:
            technicals["sma20"] = round(float(closes.rolling(20).mean().iloc[-1]), 2)
        if len(closes) >= 50:
            technicals["sma50"] = round(float(closes.rolling(50).mean().iloc[-1]), 2)

        if len(closes) >= 15:
            delta = closes.diff()
            gain = delta.where(delta > 0, 0.0).rolling(14).mean()
            loss = (-delta.where(delta < 0, 0.0)).rolling(14).mean()
            rs = gain / loss
            rsi_series = 100 - (100 / (1 + rs))
            technicals["rsi"] = round(float(rsi_series.iloc[-1]), 2)

        # Also store the full series for charting
        technicals["sma20_series"] = (
            closes.rolling(20).mean().round(2).tolist() if len(closes) >= 20 else []
        )
        technicals["sma50_series"] = (
            closes.rolling(50).mean().round(2).tolist() if len(closes) >= 50 else []
        )

        return technicals

    # ------------------------------------------------------------------
    # AI analysis
    # ------------------------------------------------------------------

    def analyze_sentiment_with_ai(
        self, news_articles: list[dict], technicals: dict | None = None
    ) -> dict:
        """Use OpenAI to analyze news sentiment and provide an investment recommendation."""
        if not news_articles:
            return {
                "summary": "No recent news articles found.",
                "sentiment": "Neutral",
                "recommendation": "Hold",
                "reasoning": "Insufficient news data to make a recommendation.",
            }

        if self._openai_client is None:
            logger.warning("OpenAI API key not set — falling back to mock analysis.")
            return self._mock_ai_analysis(news_articles)

        news_text = "\n\n".join(
            f"Title: {a['title']}\nDescription: {a.get('description', '')}"
            for a in news_articles[:5]
        )

        tech_section = ""
        if technicals:
            parts = []
            if "rsi" in technicals:
                parts.append(f"RSI-14: {technicals['rsi']}")
            if "sma20" in technicals:
                parts.append(f"SMA-20: ${technicals['sma20']}")
            if "sma50" in technicals:
                parts.append(f"SMA-50: ${technicals['sma50']}")
            if parts:
                tech_section = "\n\nTechnical indicators:\n" + ", ".join(parts)

        prompt = f"""You are a senior financial analyst. Based on the news articles and technical indicators below, provide:
1. A concise summary of key points (3-4 sentences)
2. Overall market sentiment (Positive, Neutral, or Negative)
3. An investment recommendation (Buy, Hold, or Sell)
4. Brief reasoning that references both news sentiment and technicals where relevant

News articles:
{news_text}{tech_section}

Respond ONLY with a JSON object using this exact structure:
{{
    "summary": "...",
    "sentiment": "Positive|Neutral|Negative",
    "recommendation": "Buy|Hold|Sell",
    "reasoning": "..."
}}"""

        try:
            response = self._openai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system",
                        "content": "You are a financial analyst. Always respond with valid JSON only.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.4,
                max_tokens=500,
            )

            raw = response.choices[0].message.content.strip()
            start = raw.find("{")
            end = raw.rfind("}") + 1
            if start != -1 and end > start:
                return json.loads(raw[start:end])
            raise ValueError("No JSON object found in response")

        except Exception as exc:
            logger.error("OpenAI analysis failed: %s", exc)
            return self._mock_ai_analysis(news_articles)

    def _mock_ai_analysis(self, news_articles: list[dict]) -> dict:
        """Keyword-based fallback when OpenAI is unavailable."""
        positive_words = {"rise", "gain", "growth", "profit", "success", "positive", "up", "high", "record", "beat", "surge"}
        negative_words = {"fall", "drop", "decline", "loss", "risk", "negative", "down", "low", "concern", "worry", "miss", "cut"}

        pos = neg = 0
        for article in news_articles[:5]:
            words = set(article["title"].lower().split())
            pos += len(words & positive_words)
            neg += len(words & negative_words)

        if pos > neg:
            sentiment, recommendation, reasoning = (
                "Positive", "Buy",
                "Recent news suggests positive developments for the company.",
            )
        elif neg > pos:
            sentiment, recommendation, reasoning = (
                "Negative", "Sell",
                "Recent news indicates challenges that may affect company performance.",
            )
        else:
            sentiment, recommendation, reasoning = (
                "Neutral", "Hold",
                "Mixed or neutral news coverage does not suggest a change in position.",
            )

        summary = f"Recent news includes: {news_articles[0]['title']}."
        if len(news_articles) > 1:
            summary += f" Also: {news_articles[1]['title']}."

        return {
            "summary": summary,
            "sentiment": sentiment,
            "recommendation": recommendation,
            "reasoning": reasoning,
        }

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    def analyze(self, ticker: str) -> dict:
        """Perform a complete analysis on a stock ticker."""
        ticker = ticker.upper()
        logger.info("Starting analysis for %s", ticker)

        company_info = self.get_company_info(ticker)
        company_name = company_info["name"]

        news_articles = self.fetch_news(ticker, company_name)
        stock_data = self.fetch_stock_data(ticker)

        technicals = self._calculate_technicals(stock_data)
        ai_analysis = self.analyze_sentiment_with_ai(news_articles, technicals)

        price_data: list[dict] = []
        volume_data: list[dict] = []
        for date, row in stock_data.iterrows():
            price_data.append({"date": date.strftime("%Y-%m-%d"), "close": float(row["Close"])})
            if "Volume" in row:
                volume_data.append({"date": date.strftime("%Y-%m-%d"), "volume": int(row["Volume"])})

        if len(stock_data) > 0:
            closes = stock_data["Close"]
            if isinstance(closes, pd.DataFrame):
                closes = closes.iloc[:, 0]
            current_price = float(closes.iloc[-1])
            price_change = float(closes.iloc[-1] - closes.iloc[0])
            price_change_pct = float((price_change / closes.iloc[0]) * 100)
        else:
            current_price = price_change = price_change_pct = None

        logger.info("Analysis complete for %s: %s", ticker, ai_analysis.get("recommendation"))

        return {
            "ticker": ticker,
            "company_name": company_name,
            "current_price": current_price,
            "price_change": price_change,
            "price_change_pct": price_change_pct,
            "analysis": ai_analysis,
            "company_info": company_info,
            "news": news_articles[:5],
            "price_data": price_data,
            "volume_data": volume_data,
            "technicals": {k: v for k, v in technicals.items() if not k.endswith("_series")},
            "sma20_series": technicals.get("sma20_series", []),
            "sma50_series": technicals.get("sma50_series", []),
        }
