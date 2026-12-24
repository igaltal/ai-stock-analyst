"""
Data-source coordination for the AI Stock Analyst.

Provides a unified, cached interface over several real financial-data providers:

* :class:`YahooFinanceSource`  – real prices, company profiles, and upcoming
  earnings/dividend events via :class:`~app.models.yahoo_client.YahooClient`.
* :class:`NewsScraper`         – live investment headlines from RSS feeds.
* :class:`AlphaVantageSource`  – optional secondary price/profile provider.
* :class:`MockDataSource`      – deterministic fallback so the UI never breaks.

The :class:`FinancialDataManager` fans requests across these sources with TTL
caching and graceful degradation.
"""

from __future__ import annotations

import logging
import os
import random
from abc import ABC, abstractmethod
from datetime import datetime, timedelta

import pandas as pd
import requests
from cachetools import TTLCache

from app.models.news_scraper import NewsScraper
from app.models.yahoo_client import YahooClient

logger = logging.getLogger(__name__)


class DataSource(ABC):
    """Abstract base class for all price/profile data sources."""

    @abstractmethod
    def get_stock_data(self, ticker: str, period: str = "6mo") -> pd.DataFrame:
        ...

    @abstractmethod
    def get_company_info(self, ticker: str) -> dict:
        ...

    def get_calendar_events(self, ticker: str) -> list[dict]:  # optional
        return []


# ---------------------------------------------------------------------------
# Yahoo Finance (primary, real data)
# ---------------------------------------------------------------------------

class YahooFinanceSource(DataSource):
    """Real Yahoo Finance data via the direct JSON client."""

    _EMPTY = {
        "name": "", "sector": "Unknown", "industry": "Unknown", "website": "",
        "description": "", "country": "", "city": "", "employees": 0,
    }

    def __init__(self) -> None:
        self.client = YahooClient()

    def get_stock_data(self, ticker: str, period: str = "6mo") -> pd.DataFrame:
        return self.client.get_price_history(ticker, period)

    def get_company_info(self, ticker: str) -> dict:
        profile = self.client.get_company_profile(ticker)
        if profile and profile.get("name"):
            return profile
        # Crumb throttled: at least resolve the real name via the search endpoint.
        search = self.client.get_quote_search(ticker)
        if search.get("name"):
            return {**self._EMPTY, "name": search["name"]}
        return {**self._EMPTY, "name": ""}

    def get_calendar_events(self, ticker: str) -> list[dict]:
        return self.client.get_calendar_events(ticker)

    def get_fundamentals(self, ticker: str) -> dict:
        return self.client.get_fundamentals(ticker)


# ---------------------------------------------------------------------------
# Alpha Vantage (optional secondary)
# ---------------------------------------------------------------------------

class AlphaVantageSource(DataSource):
    """Alpha Vantage data source (used only if an API key is configured)."""

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key or os.environ.get("ALPHA_VANTAGE_API_KEY", "")

    def get_stock_data(self, ticker: str, period: str = "6mo") -> pd.DataFrame:
        if not self.api_key:
            return pd.DataFrame()
        try:
            url = (
                "https://www.alphavantage.co/query?function=TIME_SERIES_DAILY"
                f"&symbol={ticker}&outputsize=full&apikey={self.api_key}"
            )
            resp = requests.get(url, timeout=20)
            resp.raise_for_status()
            data = resp.json()
            series = data.get("Time Series (Daily)")
            if not series:
                return pd.DataFrame()
            df = pd.DataFrame.from_dict(series, orient="index")
            df.index = pd.DatetimeIndex(df.index)
            df.columns = [c.split(". ")[1].capitalize() for c in df.columns]
            df = df.sort_index()
            for col in df.columns:
                df[col] = pd.to_numeric(df[col])
            days = {"1mo": 30, "3mo": 90, "6mo": 180, "1y": 365}.get(period, 180)
            return df.tail(days)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Alpha Vantage request failed for %s: %s", ticker, exc)
        return pd.DataFrame()

    def get_company_info(self, ticker: str) -> dict:
        empty = {"name": "", "sector": "Unknown", "industry": "Unknown", "website": "",
                 "description": "", "country": "", "city": "", "employees": 0}
        if not self.api_key:
            return empty
        try:
            url = f"https://www.alphavantage.co/query?function=OVERVIEW&symbol={ticker}&apikey={self.api_key}"
            resp = requests.get(url, timeout=20)
            resp.raise_for_status()
            data = resp.json()
            if not data or "Symbol" not in data:
                return empty
            emp = data.get("FullTimeEmployees", "")
            return {
                "name": data.get("Name", ""),
                "sector": data.get("Sector", "Unknown"),
                "industry": data.get("Industry", "Unknown"),
                "website": "",
                "description": data.get("Description", ""),
                "country": data.get("Country", ""),
                "city": "",
                "employees": int(emp) if str(emp).isdigit() else 0,
            }
        except Exception as exc:  # noqa: BLE001
            logger.warning("Alpha Vantage company info failed for %s: %s", ticker, exc)
        return empty


# ---------------------------------------------------------------------------
# Mock fallback
# ---------------------------------------------------------------------------

class MockDataSource(DataSource):
    """Deterministic-ish synthetic data so the demo always renders."""

    def get_stock_data(self, ticker: str, period: str = "6mo") -> pd.DataFrame:
        logger.info("Using synthetic price data for %s", ticker)
        days = {"1mo": 30, "3mo": 90, "6mo": 180, "1y": 365}.get(period, 180)
        end = datetime.now()
        dates = pd.date_range(start=end - timedelta(days=days), end=end, freq="D")
        base = 150.0
        closes = [base + i * 0.4 + random.uniform(-6, 6) for i in range(len(dates))]
        df = pd.DataFrame(
            {
                "Open": closes,
                "High": [p + random.uniform(0, 3) for p in closes],
                "Low": [p - random.uniform(0, 3) for p in closes],
                "Close": closes,
                "Volume": [random.randint(5_000_000, 20_000_000) for _ in closes],
            },
            index=dates,
        )
        df.attrs["meta"] = {
            "fiftyTwoWeekLow": min(closes),
            "fiftyTwoWeekHigh": max(closes),
            "regularMarketPrice": closes[-1],
        }
        df.attrs["synthetic"] = True
        return df

    def get_company_info(self, ticker: str) -> dict:
        return {
            "name": f"{ticker} Corporation",
            "sector": random.choice(["Technology", "Healthcare", "Finance", "Energy"]),
            "industry": random.choice(["Software", "Semiconductors", "Banking", "Retail"]),
            "website": f"https://www.{ticker.lower()}.com",
            "description": f"Synthetic profile for {ticker}. Live data was unavailable.",
            "country": "United States",
            "city": "",
            "employees": random.randint(1_000, 200_000),
        }

    def get_calendar_events(self, ticker: str) -> list[dict]:
        now = datetime.now()
        return [
            {"type": "earnings", "label": "Earnings Report",
             "date": (now + timedelta(days=random.randint(20, 60))).strftime("%Y-%m-%d"),
             "detail": "Projected quarterly results"},
            {"type": "dividend", "label": "Ex-Dividend Date",
             "date": (now + timedelta(days=random.randint(5, 25))).strftime("%Y-%m-%d"),
             "detail": ""},
        ]


# ---------------------------------------------------------------------------
# Manager with TTL caching
# ---------------------------------------------------------------------------

class FinancialDataManager:
    """Coordinates real data sources with TTL caching and graceful fallback."""

    def __init__(
        self,
        news_api_key: str | None = None,
        alpha_vantage_api_key: str | None = None,
    ) -> None:
        self.yahoo = YahooFinanceSource()
        self.alpha = AlphaVantageSource(api_key=alpha_vantage_api_key)
        self.mock = MockDataSource()
        self.news_scraper = NewsScraper()
        self.news_api_key = news_api_key

        self._price_sources: list[DataSource] = [self.yahoo, self.alpha, self.mock]

        self._stock_cache: TTLCache = TTLCache(maxsize=64, ttl=900)     # 15 min
        self._news_cache: TTLCache = TTLCache(maxsize=64, ttl=1800)     # 30 min
        self._info_cache: TTLCache = TTLCache(maxsize=128, ttl=3600)    # 60 min
        self._events_cache: TTLCache = TTLCache(maxsize=128, ttl=3600)  # 60 min
        self._fund_cache: TTLCache = TTLCache(maxsize=128, ttl=3600)    # 60 min
        self._bench_cache: TTLCache = TTLCache(maxsize=4, ttl=900)      # 15 min

    # -- prices -------------------------------------------------------------

    def get_stock_data(self, ticker: str, period: str = "1y") -> pd.DataFrame:
        key = f"{ticker}:{period}"
        if key in self._stock_cache:
            return self._stock_cache[key]
        for source in self._price_sources:
            df = source.get_stock_data(ticker, period)
            if not df.empty and len(df) > 5:
                self._stock_cache[key] = df
                return df
        return pd.DataFrame()

    def get_benchmark(self, period: str = "1y", symbol: str = "SPY") -> pd.DataFrame:
        key = f"{symbol}:{period}"
        if key in self._bench_cache:
            return self._bench_cache[key]
        df = self.yahoo.get_stock_data(symbol, period)
        if not df.empty:
            self._bench_cache[key] = df
        return df

    # -- fundamentals / analyst consensus (best-effort) ---------------------

    def get_fundamentals(self, ticker: str) -> dict:
        if ticker in self._fund_cache:
            return self._fund_cache[ticker]
        data = self.yahoo.get_fundamentals(ticker)
        self._fund_cache[ticker] = data
        return data

    # -- company info -------------------------------------------------------

    def get_company_info(self, ticker: str) -> dict:
        if ticker in self._info_cache:
            return self._info_cache[ticker]
        for source in (self.yahoo, self.alpha):
            info = source.get_company_info(ticker)
            if info and info.get("name"):
                self._info_cache[ticker] = info
                return info
        fallback = self.mock.get_company_info(ticker)
        self._info_cache[ticker] = fallback
        return fallback

    # -- upcoming events ----------------------------------------------------

    def get_calendar_events(self, ticker: str) -> list[dict]:
        if ticker in self._events_cache:
            return self._events_cache[ticker]
        events = self.yahoo.get_calendar_events(ticker)
        if not events:
            events = self.mock.get_calendar_events(ticker)
        self._events_cache[ticker] = events
        return events

    # -- news ---------------------------------------------------------------

    def get_news(
        self, ticker: str, company_name: str | None = None, days: int = 14
    ) -> list[dict]:
        key = f"{ticker}:{days}"
        if key in self._news_cache:
            return self._news_cache[key]

        articles = self.news_scraper.scrape(ticker, company_name, days=days)

        # Optional NewsAPI enrichment when a key is present.
        if not articles and self.news_api_key:
            articles = self._newsapi(ticker, company_name, days)

        self._news_cache[key] = articles
        return articles

    def _newsapi(self, ticker: str, company_name: str | None, days: int) -> list[dict]:
        try:
            from newsapi import NewsApiClient

            client = NewsApiClient(api_key=self.news_api_key)
            now = datetime.now()
            result = client.get_everything(
                q=company_name or ticker,
                from_param=(now - timedelta(days=days)).strftime("%Y-%m-%d"),
                to=now.strftime("%Y-%m-%d"),
                language="en", sort_by="relevancy", page_size=12,
            )
            from app.models.news_scraper import tag_sentiment

            articles = []
            for a in result.get("articles", []):
                a["sentiment"] = tag_sentiment(a.get("title", ""))
                articles.append(a)
            return articles
        except Exception as exc:  # noqa: BLE001
            logger.warning("NewsAPI request failed: %s", exc)
            return []
