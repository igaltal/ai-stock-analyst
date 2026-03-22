"""
Data sources management module for AI Stock Analyst.
Provides a unified interface to multiple financial data providers with TTL caching.
"""

import logging
import os
import random
import time
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from io import StringIO

import pandas as pd
import requests
from cachetools import TTLCache

logger = logging.getLogger(__name__)


# Abstract base

class DataSource(ABC):
    """Abstract base class for all data sources."""

    @abstractmethod
    def get_stock_data(self, ticker: str, period: str = "1mo") -> pd.DataFrame:
        """Return historical OHLCV data as a DataFrame."""

    @abstractmethod
    def get_company_info(self, ticker: str) -> dict:
        """Return a dict with name, sector, industry, website, description, country, employees."""

    @abstractmethod
    def get_news(self, ticker: str, days: int = 7) -> list[dict]:
        """Return a list of news article dicts."""


# ---------------------------------------------------------------------------
# Yahoo Finance
# ---------------------------------------------------------------------------

class YahooFinanceSource(DataSource):
    """Yahoo Finance data source."""

    _USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/91.0.4472.124 Safari/537.36",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/92.0.4515.107 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:89.0) Gecko/20100101 Firefox/89.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/14.1.1 Safari/605.1.15",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/99.0.4844.83 Safari/537.36",
    ]

    _COMMON_COMPANIES: dict[str, dict] = {
        "AAPL": {
            "name": "Apple Inc.", "sector": "Technology", "industry": "Consumer Electronics",
            "country": "United States", "employees": 164000, "website": "https://www.apple.com",
            "description": "Apple Inc. designs, manufactures, and markets smartphones, personal computers, tablets, wearables, and accessories worldwide.",
        },
        "MSFT": {
            "name": "Microsoft Corporation", "sector": "Technology", "industry": "Software—Infrastructure",
            "country": "United States", "employees": 221000, "website": "https://www.microsoft.com",
            "description": "Microsoft Corporation develops, licenses, and supports software, services, devices, and solutions worldwide.",
        },
        "GOOGL": {
            "name": "Alphabet Inc.", "sector": "Communication Services", "industry": "Internet Content & Information",
            "country": "United States", "employees": 156000, "website": "https://abc.xyz",
            "description": "Alphabet Inc. provides various products and platforms globally, operating through Google Services, Google Cloud, and Other Bets segments.",
        },
        "AMZN": {
            "name": "Amazon.com, Inc.", "sector": "Consumer Cyclical", "industry": "Internet Retail",
            "country": "United States", "employees": 1540000, "website": "https://www.amazon.com",
            "description": "Amazon.com, Inc. engages in retail, cloud computing (AWS), digital streaming, and artificial intelligence.",
        },
        "META": {
            "name": "Meta Platforms, Inc.", "sector": "Communication Services", "industry": "Internet Content & Information",
            "country": "United States", "employees": 86482, "website": "https://about.meta.com",
            "description": "Meta Platforms builds technologies that help people connect, find communities, and grow businesses.",
        },
        "TSLA": {
            "name": "Tesla, Inc.", "sector": "Consumer Cyclical", "industry": "Auto Manufacturers",
            "country": "United States", "employees": 127855, "website": "https://www.tesla.com",
            "description": "Tesla designs, develops, manufactures, and sells electric vehicles and energy generation and storage systems.",
        },
        "NVDA": {
            "name": "NVIDIA Corporation", "sector": "Technology", "industry": "Semiconductors",
            "country": "United States", "employees": 26196, "website": "https://www.nvidia.com",
            "description": "NVIDIA provides graphics, compute, and networking solutions powering AI, gaming, and data centers.",
        },
        "NFLX": {
            "name": "Netflix, Inc.", "sector": "Communication Services", "industry": "Entertainment",
            "country": "United States", "employees": 12800, "website": "https://www.netflix.com",
            "description": "Netflix offers streaming entertainment including TV series, documentaries, and feature films.",
        },
        "JPM": {
            "name": "JPMorgan Chase & Co.", "sector": "Financial Services", "industry": "Banks—Diversified",
            "country": "United States", "employees": 293723, "website": "https://www.jpmorganchase.com",
            "description": "JPMorgan Chase operates as a global financial services company across consumer banking, investment banking, and asset management.",
        },
        "V": {
            "name": "Visa Inc.", "sector": "Financial Services", "industry": "Credit Services",
            "country": "United States", "employees": 26500, "website": "https://www.visa.com",
            "description": "Visa operates VisaNet, a global payments technology network enabling authorization, clearing, and settlement.",
        },
    }

    def __init__(self) -> None:
        self._last_request_time: float = 0.0
        self._min_interval: float = 1.5

    def _random_ua(self) -> str:
        return random.choice(self._USER_AGENTS)

    def _rate_limit(self) -> None:
        elapsed = time.time() - self._last_request_time
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_request_time = time.time()

    def get_stock_data(self, ticker: str, period: str = "1mo") -> pd.DataFrame:
        self._rate_limit()
        try:
            import yfinance as yf
            session = requests.Session()
            session.headers["User-Agent"] = self._random_ua()
            data = yf.download(ticker, period=period, progress=False, timeout=15, session=session)
            if not data.empty and len(data) > 5:
                return data
        except Exception as exc:
            logger.warning("yfinance download failed for %s: %s", ticker, exc)

        time.sleep(random.uniform(1.0, 2.0))

        try:
            now = datetime.now()
            days_back = 90 if period == "3mo" else 30
            period1 = int((now - timedelta(days=days_back)).timestamp())
            period2 = int(now.timestamp())
            domain = random.choice(["query1.finance.yahoo.com", "query2.finance.yahoo.com"])
            url = (
                f"https://{domain}/v7/finance/download/{ticker}"
                f"?period1={period1}&period2={period2}&interval=1d&events=history&_={int(time.time())}"
            )
            resp = requests.get(url, headers={"User-Agent": self._random_ua()}, timeout=15)
            if resp.status_code == 200:
                data = pd.read_csv(StringIO(resp.text), parse_dates=["Date"])
                data.set_index("Date", inplace=True)
                return data
            logger.warning("Yahoo Finance API returned %s for %s", resp.status_code, ticker)
        except Exception as exc:
            logger.warning("Yahoo Finance API request failed for %s: %s", ticker, exc)

        time.sleep(random.uniform(2.0, 3.0))

        try:
            import yfinance as yf
            data = yf.Ticker(ticker).history(period=period)
            if not data.empty and len(data) > 5:
                return data
        except Exception as exc:
            logger.error("All Yahoo Finance methods failed for %s: %s", ticker, exc)

        return pd.DataFrame()

    def get_company_info(self, ticker: str) -> dict:
        if ticker in self._COMMON_COMPANIES:
            return self._COMMON_COMPANIES[ticker]

        self._rate_limit()
        try:
            import yfinance as yf
            session = requests.Session()
            session.headers["User-Agent"] = self._random_ua()
            time.sleep(random.uniform(0.5, 1.5))
            info = yf.Ticker(ticker, session=session).info
            if "longName" in info:
                return {
                    "name": info.get("longName", ticker),
                    "sector": info.get("sector", "Unknown"),
                    "industry": info.get("industry", "Unknown"),
                    "website": info.get("website", ""),
                    "description": info.get("longBusinessSummary", ""),
                    "country": info.get("country", ""),
                    "employees": info.get("fullTimeEmployees", 0),
                }
        except Exception as exc:
            logger.warning("Failed to get company info for %s: %s", ticker, exc)

        return {"name": ticker, "sector": "Unknown", "industry": "Unknown", "website": "", "description": "", "country": "", "employees": 0}

    def get_news(self, ticker: str, days: int = 7) -> list[dict]:
        return []


# ---------------------------------------------------------------------------
# Alpha Vantage
# ---------------------------------------------------------------------------

class AlphaVantageSource(DataSource):
    """Alpha Vantage data source."""

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key or os.environ.get("ALPHA_VANTAGE_API_KEY", "")

    def get_stock_data(self, ticker: str, period: str = "1mo") -> pd.DataFrame:
        if not self.api_key:
            return pd.DataFrame()
        try:
            output_size = "compact" if period == "1mo" else "full"
            url = (
                f"https://www.alphavantage.co/query?function=TIME_SERIES_DAILY"
                f"&symbol={ticker}&outputsize={output_size}&apikey={self.api_key}"
            )
            resp = requests.get(url, timeout=15)
            resp.raise_for_status()
            data = resp.json()

            if "Time Series (Daily)" not in data:
                logger.warning("Alpha Vantage error for %s: %s", ticker, data.get("Error Message", data))
                return pd.DataFrame()

            df = pd.DataFrame.from_dict(data["Time Series (Daily)"], orient="index")
            df.index = pd.DatetimeIndex(df.index)
            df.columns = [col.split(". ")[1].capitalize() for col in df.columns]
            df = df.iloc[:90 if period == "3mo" else 30]
            for col in df.columns:
                df[col] = pd.to_numeric(df[col])
            return df
        except Exception as exc:
            logger.warning("Alpha Vantage request failed for %s: %s", ticker, exc)
        return pd.DataFrame()

    def get_company_info(self, ticker: str) -> dict:
        _empty = {"name": ticker, "sector": "Unknown", "industry": "Unknown", "website": "", "description": "", "country": "", "employees": 0}
        if not self.api_key:
            return _empty
        try:
            url = f"https://www.alphavantage.co/query?function=OVERVIEW&symbol={ticker}&apikey={self.api_key}"
            resp = requests.get(url, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            if not data or "Symbol" not in data:
                return _empty
            employees_raw = data.get("FullTimeEmployees", "")
            return {
                "name": data.get("Name", ticker),
                "sector": data.get("Sector", "Unknown"),
                "industry": data.get("Industry", "Unknown"),
                "website": "",
                "description": data.get("Description", ""),
                "country": data.get("Country", ""),
                "employees": int(employees_raw) if employees_raw.isdigit() else 0,
            }
        except Exception as exc:
            logger.warning("Alpha Vantage company info failed for %s: %s", ticker, exc)
        return _empty

    def get_news(self, ticker: str, days: int = 7) -> list[dict]:
        return []


# ---------------------------------------------------------------------------
# Mock fallback
# ---------------------------------------------------------------------------

class MockDataSource(DataSource):
    """Mock data source for demo / fallback."""

    def get_stock_data(self, ticker: str, period: str = "1mo") -> pd.DataFrame:
        logger.info("Using mock stock data for %s", ticker)
        days_back = 90 if period == "3mo" else 30
        end = datetime.now()
        dates = pd.date_range(start=end - timedelta(days=days_back), end=end, freq="D")
        base = 150.0
        closes = [base + i * 0.5 + random.uniform(-5, 5) for i in range(len(dates))]
        return pd.DataFrame(
            {
                "Open": closes,
                "High": [p + random.uniform(0, 2) for p in closes],
                "Low": [p - random.uniform(0, 2) for p in closes],
                "Close": closes,
                "Volume": [random.randint(5_000_000, 15_000_000) for _ in closes],
            },
            index=dates,
        )

    def get_company_info(self, ticker: str) -> dict:
        return {
            "name": f"{ticker} Corporation",
            "sector": random.choice(["Technology", "Healthcare", "Finance", "Consumer Goods", "Energy"]),
            "industry": random.choice(["Software", "Hardware", "Pharmaceuticals", "Banking", "Retail"]),
            "website": f"https://www.{ticker.lower()}.com",
            "description": f"Demo description for {ticker}. No actual data available.",
            "country": random.choice(["USA", "Canada", "UK", "Germany", "Japan"]),
            "employees": random.randint(1_000, 100_000),
        }

    def get_news(self, ticker: str, days: int = 7) -> list[dict]:
        now = datetime.now()
        headlines = [
            f"{ticker} Reports Strong Quarterly Results",
            f"{ticker} Announces New Product Launch",
            f"Analysts Upgrade {ticker} Stock Rating",
            f"{ticker} Expands into New Markets",
            f"CEO of {ticker} Discusses Future Growth",
        ]
        return [
            {
                "title": h,
                "description": f"Sample article about {ticker}. No actual data available.",
                "source": {"name": random.choice(["Bloomberg", "CNBC", "Reuters", "WSJ"])},
                "url": f"https://example.com/news/{ticker.lower()}/{i}",
                "publishedAt": (now - timedelta(days=i)).strftime("%Y-%m-%d"),
            }
            for i, h in enumerate(headlines)
        ]


# ---------------------------------------------------------------------------
# Manager with TTL caching
# ---------------------------------------------------------------------------

class FinancialDataManager:
    """Coordinates multiple data sources with TTL caching."""

    def __init__(
        self,
        news_api_key: str | None = None,
        alpha_vantage_api_key: str | None = None,
    ) -> None:
        self._sources: list[DataSource] = [
            YahooFinanceSource(),
            AlphaVantageSource(api_key=alpha_vantage_api_key),
            MockDataSource(),
        ]
        self.news_api_key = news_api_key

        # TTL caches: stock data 15 min, news 30 min, company info 1 hr
        self._stock_cache: TTLCache = TTLCache(maxsize=50, ttl=900)
        self._news_cache: TTLCache = TTLCache(maxsize=50, ttl=1800)
        self._info_cache: TTLCache = TTLCache(maxsize=100, ttl=3600)

    def get_stock_data(self, ticker: str, period: str = "1mo") -> pd.DataFrame:
        key = f"{ticker}:{period}"
        if key in self._stock_cache:
            logger.info("Cache hit — stock data for %s", key)
            return self._stock_cache[key]

        for source in self._sources:
            data = source.get_stock_data(ticker, period)
            if not data.empty and len(data) > 5:
                self._stock_cache[key] = data
                return data

        logger.error("All data sources failed for %s", ticker)
        return pd.DataFrame()

    def get_company_info(self, ticker: str) -> dict:
        if ticker in self._info_cache:
            logger.info("Cache hit — company info for %s", ticker)
            return self._info_cache[ticker]

        for source in self._sources:
            info = source.get_company_info(ticker)
            if info and info["name"] != ticker:
                self._info_cache[ticker] = info
                return info

        fallback = self._sources[-1].get_company_info(ticker)
        self._info_cache[ticker] = fallback
        return fallback

    def get_news(
        self, ticker: str, company_name: str | None = None, days: int = 7
    ) -> list[dict]:
        key = f"{ticker}:{days}"
        if key in self._news_cache:
            logger.info("Cache hit — news for %s", key)
            return self._news_cache[key]

        articles: list[dict] = []
        if self.news_api_key:
            try:
                from newsapi import NewsApiClient
                client = NewsApiClient(api_key=self.news_api_key)
                now = datetime.now()
                from_date = (now - timedelta(days=days)).strftime("%Y-%m-%d")
                to_date = now.strftime("%Y-%m-%d")

                query = company_name or ticker
                result = client.get_everything(
                    q=query, from_param=from_date, to=to_date,
                    language="en", sort_by="relevancy", page_size=10,
                )
                if result["totalResults"] > 0:
                    articles = result["articles"]
                elif company_name and query != ticker:
                    result = client.get_everything(
                        q=ticker, from_param=from_date, to=to_date,
                        language="en", sort_by="relevancy", page_size=10,
                    )
                    articles = result.get("articles", [])
            except Exception as exc:
                logger.warning("NewsAPI request failed: %s", exc)

        if not articles:
            for source in self._sources:
                articles = source.get_news(ticker, days)
                if articles:
                    break

        self._news_cache[key] = articles
        return articles
