"""
Quantitative intelligence engine.

Turns raw price history, news sentiment, and corporate-event data into a
transparent, reproducible recommendation:

* a weighted **signal matrix** (RSI, MACD, moving-average cross, momentum,
  trend, volatility, 52-week position, volume, news sentiment),
* a **confidence percentage** and a **Buy / Hold / Sell probability
  distribution** derived deterministically from those signals,
* a short-term **price forecast** with a statistical confidence band, and
* a merged **timeline** of recent and upcoming market events.

Every number is computed from the underlying data — nothing is random — so the
same inputs always yield the same output.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

import numpy as np
import pandas as pd

# Relative weights of each signal in the composite score.
SIGNAL_WEIGHTS = {
    "trend": 1.4,
    "sma_cross": 1.2,
    "macd": 1.1,
    "momentum": 1.1,
    "rsi": 1.0,
    "week52": 0.9,
    "volume": 0.6,
    "sentiment": 1.6,
}


def _closes(df: pd.DataFrame) -> pd.Series:
    closes = df["Close"]
    if isinstance(closes, pd.DataFrame):
        closes = closes.iloc[:, 0]
    return closes.dropna().astype(float)


def _clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _softmax(xs: list[float], temp: float = 0.5) -> list[float]:
    m = max(xs)
    exps = [math.exp((x - m) / temp) for x in xs]
    total = sum(exps)
    return [e / total for e in exps]


# ---------------------------------------------------------------------------
# Technical signals
# ---------------------------------------------------------------------------

def compute_technicals(df: pd.DataFrame) -> dict:
    """Compute raw technical indicators (values + full series for charting)."""
    closes = _closes(df)
    out: dict = {"n": len(closes)}
    if len(closes) < 5:
        return out

    out["last_price"] = round(float(closes.iloc[-1]), 2)

    if len(closes) >= 20:
        out["sma20"] = round(float(closes.rolling(20).mean().iloc[-1]), 2)
        out["sma20_series"] = closes.rolling(20).mean().round(2).tolist()
    if len(closes) >= 50:
        out["sma50"] = round(float(closes.rolling(50).mean().iloc[-1]), 2)
        out["sma50_series"] = closes.rolling(50).mean().round(2).tolist()

    # RSI-14 (Wilder-style simple rolling mean).
    if len(closes) >= 15:
        delta = closes.diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean()
        rs = gain / loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        # No losses over the window → maximum strength (RSI 100), not NaN.
        rsi = rsi.where(loss != 0, 100.0)
        last_rsi = rsi.iloc[-1]
        out["rsi"] = round(float(last_rsi), 2) if pd.notna(last_rsi) else 50.0

    # MACD (12/26/9).
    if len(closes) >= 26:
        ema12 = closes.ewm(span=12, adjust=False).mean()
        ema26 = closes.ewm(span=26, adjust=False).mean()
        macd = ema12 - ema26
        signal = macd.ewm(span=9, adjust=False).mean()
        out["macd"] = round(float(macd.iloc[-1]), 3)
        out["macd_signal"] = round(float(signal.iloc[-1]), 3)
        out["macd_hist"] = round(float(macd.iloc[-1] - signal.iloc[-1]), 3)

    # Momentum: % change over 5 and 20 sessions.
    if len(closes) >= 6:
        out["mom_5d"] = round(float((closes.iloc[-1] / closes.iloc[-6] - 1) * 100), 2)
    if len(closes) >= 21:
        out["mom_20d"] = round(float((closes.iloc[-1] / closes.iloc[-21] - 1) * 100), 2)

    # Annualised volatility from daily log returns.
    rets = np.log(closes / closes.shift(1)).dropna()
    if len(rets) >= 10:
        out["volatility_annual"] = round(float(rets.std() * math.sqrt(252) * 100), 2)
        out["daily_drift"] = float(rets.tail(20).mean())
        out["daily_vol"] = float(rets.tail(20).std())

    # 30-session linear trend slope, normalised to % per day.
    window = closes.tail(30)
    if len(window) >= 10:
        x = np.arange(len(window))
        slope = np.polyfit(x, window.values, 1)[0]
        out["trend_slope_pct"] = round(float(slope / window.mean() * 100), 3)

    # 52-week position from chart meta (falls back to the visible window).
    meta = df.attrs.get("meta", {}) or {}
    low = meta.get("fiftyTwoWeekLow") or float(closes.min())
    high = meta.get("fiftyTwoWeekHigh") or float(closes.max())
    if high > low:
        out["week52_low"] = round(float(low), 2)
        out["week52_high"] = round(float(high), 2)
        out["week52_pos"] = round(float((closes.iloc[-1] - low) / (high - low) * 100), 1)

    # Volume trend: last 5 sessions vs prior 20-session average.
    if "Volume" in df.columns:
        vol = df["Volume"].dropna().astype(float)
        if len(vol) >= 25:
            recent = vol.tail(5).mean()
            base = vol.tail(25).head(20).mean()
            if base > 0:
                out["volume_ratio"] = round(float(recent / base), 2)

    return out


# ---------------------------------------------------------------------------
# Signal scoring
# ---------------------------------------------------------------------------

def _score_signals(tech: dict, sentiment_score: float, sentiment_label: str) -> list[dict]:
    """Return a list of signal dicts, each with score in [-1, 1], weight, verdict."""
    signals: list[dict] = []

    def verdict(score: float) -> str:
        if score > 0.25:
            return "Bullish"
        if score < -0.25:
            return "Bearish"
        return "Neutral"

    def add(key: str, name: str, score: float, display: str):
        score = _clip(score)
        signals.append(
            {
                "key": key,
                "name": name,
                "value": display,
                "score": round(score, 3),
                "weight": SIGNAL_WEIGHTS.get(key, 1.0),
                "verdict": verdict(score),
            }
        )

    # Trend slope.
    if "trend_slope_pct" in tech:
        s = _clip(tech["trend_slope_pct"] / 0.6)
        add("trend", "Price Trend (30d)", s, f"{tech['trend_slope_pct']:+.2f}%/day")

    # SMA cross.
    if "sma20" in tech and "sma50" in tech:
        gap = (tech["sma20"] - tech["sma50"]) / tech["sma50"] * 100
        s = _clip(gap / 3.0)
        state = "Golden (20>50)" if gap > 0 else "Death (20<50)"
        add("sma_cross", "MA Cross 20/50", s, f"{state} {gap:+.1f}%")

    # MACD histogram.
    if "macd_hist" in tech and tech.get("last_price"):
        norm = tech["macd_hist"] / tech["last_price"] * 100
        s = _clip(norm / 0.8)
        add("macd", "MACD Histogram", s, f"{tech['macd_hist']:+.3f}")

    # Momentum (20d).
    if "mom_20d" in tech:
        s = _clip(tech["mom_20d"] / 12.0)
        add("momentum", "Momentum (20d)", s, f"{tech['mom_20d']:+.2f}%")

    # RSI — mean-reverting interpretation.
    if "rsi" in tech:
        rsi = tech["rsi"]
        if rsi >= 70:
            s = -_clip((rsi - 70) / 20 + 0.3)   # overbought → bearish
        elif rsi <= 30:
            s = _clip((30 - rsi) / 20 + 0.3)     # oversold → bullish
        else:
            s = (rsi - 50) / 40                  # mild directional bias
        add("rsi", "RSI-14", s, f"{rsi:.1f}")

    # 52-week position.
    if "week52_pos" in tech:
        pos = tech["week52_pos"]
        s = _clip((pos - 50) / 50)
        add("week52", "52-Week Position", s, f"{pos:.0f}% of range")

    # Volume confirmation.
    if "volume_ratio" in tech:
        ratio = tech["volume_ratio"]
        s = _clip((ratio - 1) * 0.8)
        add("volume", "Volume Surge", s, f"{ratio:.2f}x avg")

    # News sentiment.
    add("sentiment", "News Sentiment", sentiment_score,
        f"{sentiment_label} ({sentiment_score:+.2f})")

    return signals


def score_news(articles: list[dict]) -> tuple[float, str, dict]:
    """Aggregate headline sentiment into a score in [-1, 1] + label + counts."""
    counts = {"Positive": 0, "Negative": 0, "Neutral": 0}
    for a in articles:
        counts[a.get("sentiment", "Neutral")] = counts.get(a.get("sentiment", "Neutral"), 0) + 1
    total = sum(counts.values())
    if total == 0:
        return 0.0, "Neutral", counts
    score = _clip((counts["Positive"] - counts["Negative"]) / total)
    if score > 0.15:
        label = "Positive"
    elif score < -0.15:
        label = "Negative"
    else:
        label = "Neutral"
    return round(score, 3), label, counts


# ---------------------------------------------------------------------------
# Recommendation
# ---------------------------------------------------------------------------

_REC_BANDS = [
    (0.45, "Strong Buy", "Buy"),
    (0.15, "Buy", "Buy"),
    (-0.15, "Hold", "Hold"),
    (-0.45, "Sell", "Sell"),
    (-1.01, "Strong Sell", "Sell"),
]


def build_recommendation(signals: list[dict]) -> dict:
    """Combine weighted signals into a recommendation, confidence, and probabilities."""
    if not signals:
        return {
            "recommendation": "Hold", "action": "Hold", "confidence": 50,
            "composite": 0.0, "probabilities": {"Buy": 33, "Hold": 34, "Sell": 33},
            "agreement": 0,
        }

    total_w = sum(s["weight"] for s in signals)
    composite = sum(s["score"] * s["weight"] for s in signals) / total_w
    composite = _clip(composite)

    # Probability distribution via softmax over action affinities.
    buy_aff = composite
    sell_aff = -composite
    hold_aff = 0.35 - 0.9 * abs(composite)
    probs = _softmax([buy_aff, hold_aff, sell_aff], temp=0.5)
    prob_map = {
        "Buy": round(probs[0] * 100),
        "Hold": round(probs[1] * 100),
        "Sell": round(probs[2] * 100),
    }
    # Fix rounding so it sums to 100.
    drift = 100 - sum(prob_map.values())
    prob_map[max(prob_map, key=prob_map.get)] += drift

    # Recommendation band.
    recommendation, action = "Hold", "Hold"
    for threshold, rec_label, act in _REC_BANDS:
        if composite >= threshold:
            recommendation, action = rec_label, act
            break

    # Agreement: share of signals pointing the same way as the composite.
    direction = 1 if composite >= 0 else -1
    agreeing = sum(1 for s in signals if (s["score"] > 0) == (direction > 0) and abs(s["score"]) > 0.05)
    considered = sum(1 for s in signals if abs(s["score"]) > 0.05) or 1
    agreement = round(agreeing / considered * 100)

    confidence = max(prob_map.values())

    return {
        "recommendation": recommendation,
        "action": action,
        "confidence": int(confidence),
        "composite": round(composite, 3),
        "probabilities": prob_map,
        "agreement": agreement,
    }


# ---------------------------------------------------------------------------
# Forecast
# ---------------------------------------------------------------------------

def build_forecast(tech: dict, horizon_days: int = 21) -> dict | None:
    """Project a short-term price move with a 1-sigma confidence band."""
    price = tech.get("last_price")
    if price is None:
        return None
    drift = tech.get("daily_drift", 0.0)
    vol = tech.get("daily_vol", 0.0)
    trend = tech.get("trend_slope_pct", 0.0) / 100.0  # per-day fractional

    # Blend realised drift with the regression trend, then annualise-clip.
    blended = 0.6 * drift + 0.4 * trend
    projected_move = blended * horizon_days * 100
    projected_move = max(-40.0, min(40.0, projected_move))

    band = vol * math.sqrt(horizon_days) * 100 if vol else abs(projected_move) * 0.5
    target = price * (1 + projected_move / 100)
    return {
        "horizon_days": horizon_days,
        "projected_move_pct": round(projected_move, 2),
        "target_price": round(target, 2),
        "low": round(price * (1 + (projected_move - band) / 100), 2),
        "high": round(price * (1 + (projected_move + band) / 100), 2),
        "band_pct": round(band, 2),
    }


# ---------------------------------------------------------------------------
# Event timeline (past + future)
# ---------------------------------------------------------------------------

def build_timeline(
    df: pd.DataFrame,
    calendar_events: list[dict],
    articles: list[dict],
    max_items: int = 14,
) -> list[dict]:
    """Merge recent price moves, dividends, headlines, and upcoming events."""
    today = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")
    timeline: list[dict] = []

    closes = _closes(df)

    # --- Past: notable single-session moves (>|3.5%|). ---
    if len(closes) > 1:
        pct = closes.pct_change() * 100
        big = pct[abs(pct) >= 3.5].tail(4)
        for date, move in big.items():
            d = date.strftime("%Y-%m-%d")
            timeline.append(
                {
                    "date": d,
                    "when": "past",
                    "type": "move",
                    "label": f"{'Rally' if move > 0 else 'Sell-off'} {move:+.1f}%",
                    "detail": f"Close ${closes.loc[date]:.2f}",
                }
            )

    # --- Past: dividends from chart events. ---
    events = df.attrs.get("events", {}) or {}
    for ev in (events.get("dividends", {}) or {}).values():
        d = datetime.fromtimestamp(ev["date"], tz=timezone.utc).strftime("%Y-%m-%d")
        timeline.append(
            {"date": d, "when": "past", "type": "dividend",
             "label": f"Dividend ${ev.get('amount', 0):.2f}", "detail": "Paid to shareholders"}
        )

    # --- Past: latest headline as a marker. ---
    if articles:
        top = articles[0]
        timeline.append(
            {"date": top["publishedAt"][:10], "when": "past", "type": "news",
             "label": "Latest headline", "detail": top["title"][:90]}
        )

    # --- Future: calendar events (earnings, dividends). ---
    for ev in calendar_events:
        when = "future" if ev["date"] >= today else "past"
        timeline.append(
            {"date": ev["date"], "when": when, "type": ev.get("type", "event"),
             "label": ev.get("label", "Event"), "detail": ev.get("detail", "")}
        )

    # Sort and trim, keeping a balance of past and future.
    timeline.sort(key=lambda e: e["date"])
    future = [e for e in timeline if e["when"] == "future"]
    past = [e for e in timeline if e["when"] == "past"]
    trimmed = past[-(max_items - len(future)):] + future if future else past[-max_items:]
    return trimmed
