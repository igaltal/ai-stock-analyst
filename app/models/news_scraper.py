"""
Real financial-news scraper.

Pulls live headlines about a company from public RSS feeds (Google News and
Yahoo Finance), normalises them to a common schema with real publish dates, and
tags each headline with a lightweight sentiment score. No API key required.
"""

from __future__ import annotations

import html
import logging
import re
from datetime import datetime, timezone
from urllib.parse import quote_plus

import requests

logger = logging.getLogger(__name__)

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

# Keyword lexicons for headline sentiment tagging.
_POSITIVE = {
    "surge", "soar", "jump", "rally", "gain", "gains", "rise", "rises", "record",
    "beat", "beats", "upgrade", "upgraded", "outperform", "buy", "bullish", "growth",
    "profit", "profits", "strong", "boost", "wins", "win", "high", "highs", "top",
    "raises", "raise", "expands", "breakthrough", "optimistic", "rebound", "climb",
}
_NEGATIVE = {
    "plunge", "plunges", "drop", "drops", "fall", "falls", "slump", "sink", "sinks",
    "miss", "misses", "downgrade", "downgraded", "underperform", "sell", "bearish",
    "loss", "losses", "weak", "cut", "cuts", "slows", "slow", "concern", "concerns",
    "probe", "lawsuit", "layoffs", "recall", "warning", "warns", "crash", "tumble",
    "decline", "declines", "risk", "fears", "slowdown", "selloff",
}

_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(text: str) -> str:
    return html.unescape(_TAG_RE.sub("", text or "")).strip()


def tag_sentiment(text: str) -> str:
    """Return 'Positive' | 'Negative' | 'Neutral' for a headline."""
    words = re.findall(r"[a-z']+", (text or "").lower())
    pos = sum(1 for w in words if w in _POSITIVE)
    neg = sum(1 for w in words if w in _NEGATIVE)
    if pos > neg:
        return "Positive"
    if neg > pos:
        return "Negative"
    return "Neutral"


def _parse_date(entry) -> str:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        try:
            return datetime(*parsed[:6], tzinfo=timezone.utc).strftime("%Y-%m-%d %H:%M")
        except (ValueError, TypeError):
            pass
    return (entry.get("published") or "")[:16]


class NewsScraper:
    """Scrapes real news headlines from public RSS feeds."""

    def __init__(self) -> None:
        self._session = requests.Session()
        self._session.headers["User-Agent"] = _UA

    def _fetch_feed(self, url: str):
        try:
            import feedparser

            resp = self._session.get(url, timeout=20)
            if resp.status_code != 200:
                return []
            return feedparser.parse(resp.content).entries
        except Exception as exc:  # noqa: BLE001
            logger.warning("RSS fetch failed (%s): %s", url[:60], exc)
            return []

    def scrape(
        self, ticker: str, company_name: str | None = None, days: int = 14, limit: int = 12
    ) -> list[dict]:
        """Return a de-duplicated, date-sorted list of tagged news articles."""
        query = company_name or ticker
        google_url = (
            "https://news.google.com/rss/search?q="
            f"{quote_plus(f'{query} stock')}+when:{days}d&hl=en-US&gl=US&ceid=US:en"
        )
        yahoo_url = (
            f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"
        )

        entries = self._fetch_feed(google_url) or self._fetch_feed(yahoo_url)

        articles: list[dict] = []
        seen_titles: set[str] = set()
        for entry in entries:
            title = _strip_html(entry.get("title", ""))
            if not title:
                continue
            norm = title.lower()[:80]
            if norm in seen_titles:
                continue
            seen_titles.add(norm)

            source = ""
            if entry.get("source"):
                source = entry["source"].get("title", "") if isinstance(entry["source"], dict) else str(entry["source"])
            # Google News encodes the source as a " - Source" suffix.
            if not source and " - " in title:
                source = title.rsplit(" - ", 1)[-1]

            articles.append(
                {
                    "title": title,
                    "description": _strip_html(entry.get("summary", "")),
                    "source": {"name": source or "News"},
                    "url": entry.get("link", "#"),
                    "publishedAt": _parse_date(entry),
                    "sentiment": tag_sentiment(title),
                }
            )
            if len(articles) >= limit:
                break

        articles.sort(key=lambda a: a["publishedAt"], reverse=True)
        return articles
