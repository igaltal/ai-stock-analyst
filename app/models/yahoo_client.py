"""
Low-level Yahoo Finance client.

Talks directly to Yahoo's public JSON endpoints (no third-party wrapper) so we
get real price history, company profiles, upcoming earnings/dividend dates, and
corporate-action events. A crumb-authenticated session is established lazily and
reused; every method degrades gracefully to ``None`` / empty on failure so the
higher layers can fall back to other providers.
"""

from __future__ import annotations

import logging
import random
import time
from datetime import datetime, timezone

import pandas as pd
import requests

logger = logging.getLogger(__name__)

_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
]

# Map friendly period -> Yahoo chart range.
_RANGE_MAP = {
    "1mo": "1mo",
    "3mo": "3mo",
    "6mo": "6mo",
    "1y": "1y",
    "2y": "2y",
}


class YahooClient:
    """Thin, resilient wrapper over Yahoo Finance JSON endpoints."""

    def __init__(self) -> None:
        self._session: requests.Session | None = None
        self._crumb: str | None = None
        self._crumb_ts: float = 0.0
        self._crumb_cooldown_until: float = 0.0  # skip crumb attempts while throttled

    # ------------------------------------------------------------------
    # Session / crumb management
    # ------------------------------------------------------------------

    def _new_session(self) -> requests.Session:
        s = requests.Session()
        s.headers.update(
            {
                "User-Agent": random.choice(_USER_AGENTS),
                "Accept": "application/json,text/plain,*/*",
                "Accept-Language": "en-US,en;q=0.9",
            }
        )
        return s

    def _session_ready(self) -> requests.Session:
        """Return a session with a fresh crumb (cached ~10 min).

        If the crumb endpoint is being rate-limited, back off entirely for a
        cooldown window so crumb-gated calls fail fast instead of hammering it.
        """
        if self._session is not None and self._crumb and (time.time() - self._crumb_ts) < 600:
            return self._session
        if time.time() < self._crumb_cooldown_until:
            return self._plain_session()  # still cooling down — no crumb

        session = self._new_session()
        try:
            session.get("https://fc.yahoo.com", timeout=15)
            resp = session.get("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=15)
            crumb = resp.text.strip()
            if resp.status_code == 200 and crumb and "<" not in crumb:
                self._crumb = crumb
                self._crumb_ts = time.time()
            else:
                # Throttled or blocked — stop trying for a while.
                self._crumb = None
                self._crumb_cooldown_until = time.time() + 120
                logger.warning("Crumb unavailable (%s) — cooling down crumb calls", resp.status_code)
            self._session = session
        except Exception as exc:  # noqa: BLE001
            self._crumb_cooldown_until = time.time() + 120
            logger.warning("Failed to acquire Yahoo crumb: %s", exc)
            self._session = session
        return self._session

    def _crumb_available(self) -> bool:
        return bool(self._session_ready() and self._crumb)

    def _plain_session(self) -> requests.Session:
        """A lightweight session (no crumb priming) for endpoints that don't need auth."""
        if self._session is not None:
            return self._session
        self._session = self._new_session()
        return self._session

    def _request_json(self, url: str, session: requests.Session | None = None) -> dict | None:
        """GET a JSON endpoint with retry/backoff on 429 across both mirrors."""
        session = session or self._plain_session()
        delay = 1.0
        for attempt in range(3):
            try:
                resp = session.get(url, timeout=20)
                if resp.status_code == 429:
                    time.sleep(delay + random.uniform(0, 0.6))
                    delay *= 2
                    continue
                if resp.status_code in (401, 403):
                    self._crumb = None  # force refresh next round
                    return {"__auth_error__": True}
                if resp.status_code != 200:
                    return None
                return resp.json()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Request error (%s): %s", url[:60], exc)
                time.sleep(delay)
                delay *= 2
        return None

    # ------------------------------------------------------------------
    # Price history (chart API)
    # ------------------------------------------------------------------

    def get_price_history(self, ticker: str, period: str = "6mo") -> pd.DataFrame:
        """Return an OHLCV DataFrame indexed by date, plus ``.attrs['meta']``."""
        rng = _RANGE_MAP.get(period, "6mo")
        # The chart endpoint is public; a plain session avoids the throttled crumb dance.
        session = self._plain_session()
        for domain in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
            url = (
                f"https://{domain}/v8/finance/chart/{ticker}"
                f"?range={rng}&interval=1d&events=div%2Csplit&includeAdjustedClose=true"
            )
            payload = self._request_json(url, session)
            if not payload:
                continue
            result = (payload.get("chart") or {}).get("result")
            if not result:
                continue
            node = result[0]
            df = self._chart_to_dataframe(node)
            if not df.empty:
                df.attrs["meta"] = node.get("meta", {})
                df.attrs["events"] = node.get("events", {})
                return df
        return pd.DataFrame()

    @staticmethod
    def _chart_to_dataframe(node: dict) -> pd.DataFrame:
        timestamps = node.get("timestamp") or []
        if not timestamps:
            return pd.DataFrame()
        quote = (node.get("indicators", {}).get("quote") or [{}])[0]
        adj = node.get("indicators", {}).get("adjclose")
        index = pd.to_datetime([datetime.fromtimestamp(t, tz=timezone.utc).date() for t in timestamps])
        df = pd.DataFrame(
            {
                "Open": quote.get("open"),
                "High": quote.get("high"),
                "Low": quote.get("low"),
                "Close": quote.get("close"),
                "Volume": quote.get("volume"),
            },
            index=index,
        )
        if adj and adj[0].get("adjclose"):
            df["AdjClose"] = adj[0]["adjclose"]
        return df.dropna(subset=["Close"])

    # ------------------------------------------------------------------
    # quoteSummary (crumb required) — profile, calendar, statistics
    # ------------------------------------------------------------------

    def get_quote_summary(self, ticker: str, modules: list[str]) -> dict:
        # Fail fast when the crumb endpoint is throttled, rather than hammering it.
        if not self._crumb_available():
            return {}
        mod = "%2C".join(modules)
        for _ in range(2):  # one extra pass if the crumb was stale
            session = self._session_ready()
            for domain in ("query2.finance.yahoo.com", "query1.finance.yahoo.com"):
                url = (
                    f"https://{domain}/v10/finance/quoteSummary/{ticker}"
                    f"?modules={mod}&crumb={self._crumb or ''}"
                )
                payload = self._request_json(url, session)
                if not payload:
                    continue
                if payload.get("__auth_error__"):
                    break  # refresh crumb and retry outer loop
                result = (payload.get("quoteSummary") or {}).get("result")
                if result:
                    return result[0]
            else:
                break  # no auth error — genuine miss, stop retrying
        return {}

    # ------------------------------------------------------------------
    # Convenience helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _raw(node: dict, key: str):
        val = node.get(key)
        if isinstance(val, dict):
            return val.get("raw")
        return val

    def get_company_profile(self, ticker: str) -> dict | None:
        summary = self.get_quote_summary(ticker, ["assetProfile", "price", "summaryDetail"])
        if not summary:
            return None
        profile = summary.get("assetProfile", {}) or {}
        price = summary.get("price", {}) or {}
        name = (price.get("longName") or price.get("shortName") or "").strip()
        if not name:
            return None
        return {
            "name": name,
            "sector": profile.get("sector", "Unknown") or "Unknown",
            "industry": profile.get("industry", "Unknown") or "Unknown",
            "website": profile.get("website", "") or "",
            "description": profile.get("longBusinessSummary", "") or "",
            "country": profile.get("country", "") or "",
            "city": profile.get("city", "") or "",
            "employees": profile.get("fullTimeEmployees", 0) or 0,
        }

    def get_quote_search(self, ticker: str) -> dict:
        """Resolve a ticker's real name without a crumb (public search endpoint)."""
        url = (f"https://query1.finance.yahoo.com/v1/finance/search"
               f"?q={ticker}&quotesCount=1&newsCount=0")
        payload = self._request_json(url, self._plain_session())
        if not payload or payload.get("__auth_error__"):
            return {}
        quotes = payload.get("quotes") or []
        if not quotes:
            return {}
        q = quotes[0]
        name = q.get("longname") or q.get("shortname") or ""
        return {"name": name, "exchange": q.get("exchange", ""),
                "quote_type": q.get("quoteType", "")} if name else {}

    def get_fundamentals(self, ticker: str) -> dict:
        """Best-effort analyst consensus + fundamentals (needs a crumb)."""
        summary = self.get_quote_summary(
            ticker, ["financialData", "defaultKeyStatistics", "summaryDetail"]
        )
        if not summary:
            return {}
        fd = summary.get("financialData", {}) or {}
        ks = summary.get("defaultKeyStatistics", {}) or {}
        sd = summary.get("summaryDetail", {}) or {}
        r = self._raw
        out = {
            "target_mean": r(fd, "targetMeanPrice"),
            "target_high": r(fd, "targetHighPrice"),
            "target_low": r(fd, "targetLowPrice"),
            "rec_mean": r(fd, "recommendationMean"),
            "rec_key": fd.get("recommendationKey"),
            "n_analysts": r(fd, "numberOfAnalystOpinions"),
            "profit_margins": r(fd, "profitMargins"),
            "revenue_growth": r(fd, "revenueGrowth"),
            "earnings_growth": r(fd, "earningsGrowth"),
            "roe": r(fd, "returnOnEquity"),
            "debt_to_equity": r(fd, "debtToEquity"),
            "trailing_pe": r(sd, "trailingPE") or r(ks, "trailingPE"),
            "forward_pe": r(sd, "forwardPE") or r(ks, "forwardPE"),
            "peg": r(ks, "pegRatio"),
            "market_cap": r(sd, "marketCap") or r(ks, "marketCap"),
            "beta": r(ks, "beta") or r(sd, "beta"),
            "dividend_yield": r(sd, "dividendYield"),
        }
        return {k: v for k, v in out.items() if v is not None}

    def get_calendar_events(self, ticker: str) -> list[dict]:
        """Return upcoming events (earnings, ex-dividend, dividend) as dated dicts."""
        summary = self.get_quote_summary(
            ticker, ["calendarEvents", "summaryDetail", "defaultKeyStatistics"]
        )
        if not summary:
            return []
        events: list[dict] = []
        cal = summary.get("calendarEvents", {}) or {}

        earnings = cal.get("earnings", {}) or {}
        for ts in earnings.get("earningsDate", []) or []:
            dt = self._epoch_to_date(ts)
            if dt:
                events.append(
                    {
                        "type": "earnings",
                        "label": "Earnings Report",
                        "date": dt,
                        "detail": self._earnings_detail(earnings),
                    }
                )

        ex_div = self._epoch_to_date(cal.get("exDividendDate"))
        if ex_div:
            events.append(
                {"type": "dividend", "label": "Ex-Dividend Date", "date": ex_div, "detail": ""}
            )
        div_date = self._epoch_to_date(cal.get("dividendDate"))
        if div_date:
            events.append(
                {"type": "dividend", "label": "Dividend Payment", "date": div_date, "detail": ""}
            )
        # De-duplicate on (label, date).
        seen = set()
        unique = []
        for ev in events:
            k = (ev["label"], ev["date"])
            if k not in seen:
                seen.add(k)
                unique.append(ev)
        return unique

    @staticmethod
    def _earnings_detail(earnings: dict) -> str:
        low = YahooClient._raw(earnings, "earningsAverage")
        if low is not None:
            return f"Consensus EPS estimate: {low}"
        return "Analysts will publish quarterly results"

    @staticmethod
    def _epoch_to_date(val) -> str | None:
        if isinstance(val, dict):
            val = val.get("raw")
        if not val:
            return None
        try:
            return datetime.fromtimestamp(int(val), tz=timezone.utc).strftime("%Y-%m-%d")
        except (ValueError, OSError, TypeError):
            return None
