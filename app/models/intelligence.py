"""
Quantitative intelligence engine (multi-pillar).

Turns price history, advanced technicals, risk analytics, news sentiment, and
(when available) analyst/fundamental data into a transparent, reproducible
recommendation.

Signals are organised into **pillars** — Trend, Momentum, Mean-Reversion,
Volume/Flow, Sentiment and (optionally) Valuation/Analyst — each scored in
[-1, +1]. A weighted blend of the pillars yields the composite score, which maps
to a rating, a confidence percentage and a Buy/Hold/Sell probability
distribution. The engine also derives a risk level and an auto-generated
bull/bear thesis from the underlying numbers.

Everything is deterministic: the same inputs always produce the same output.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from app.models import quant

# Per-signal weights within their pillar.
SIGNAL_WEIGHTS = {
    "trend": 1.3, "sma_cross": 1.1, "sma200": 1.0, "adx": 1.0,
    "momentum": 1.2, "macd": 1.0, "stoch": 0.8,
    "rsi": 1.0, "bollinger": 0.9,
    "volume": 0.7, "obv": 0.8,
    "sentiment": 1.0,
    "analyst_target": 1.3, "analyst_rating": 1.1, "valuation": 0.8,
}

# Pillars: display name, member signal keys, pillar weight in the composite.
PILLARS = [
    ("trend", "Trend", ["trend", "sma_cross", "sma200", "adx"], 1.6),
    ("momentum", "Momentum", ["momentum", "macd", "stoch"], 1.3),
    ("mean_rev", "Mean-Reversion", ["rsi", "bollinger"], 0.8),
    ("flow", "Volume / Flow", ["volume", "obv"], 0.6),
    ("sentiment", "Sentiment", ["sentiment"], 1.1),
    ("valuation", "Valuation / Analyst", ["analyst_target", "analyst_rating", "valuation"], 1.4),
]
_SIGNAL_PILLAR = {sig: key for key, _, sigs, _ in PILLARS for sig in sigs}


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


def _verdict(score: float) -> str:
    if score > 0.25:
        return "Bullish"
    if score < -0.25:
        return "Bearish"
    return "Neutral"


# ---------------------------------------------------------------------------
# Technical indicators
# ---------------------------------------------------------------------------

def compute_technicals(df: pd.DataFrame) -> dict:
    """Compute the full technical indicator set plus charting series."""
    closes = _closes(df)
    out: dict = {"n": len(closes)}
    if len(closes) < 5:
        return out

    out["last_price"] = round(float(closes.iloc[-1]), 2)

    for w in (20, 50, 200):
        if len(closes) >= w:
            out[f"sma{w}"] = round(float(closes.rolling(w).mean().iloc[-1]), 2)
    out["sma20_series"] = closes.rolling(20).mean().round(2).tolist() if len(closes) >= 20 else []
    out["sma50_series"] = closes.rolling(50).mean().round(2).tolist() if len(closes) >= 50 else []

    # RSI-14.
    if len(closes) >= 15:
        delta = closes.diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean()
        rs = gain / loss.replace(0, np.nan)
        rsi = (100 - 100 / (1 + rs)).where(loss != 0, 100.0)
        last = rsi.iloc[-1]
        out["rsi"] = round(float(last), 2) if pd.notna(last) else 50.0

    # MACD (12/26/9).
    if len(closes) >= 26:
        ema12 = closes.ewm(span=12, adjust=False).mean()
        ema26 = closes.ewm(span=26, adjust=False).mean()
        macd = ema12 - ema26
        signal = macd.ewm(span=9, adjust=False).mean()
        out["macd_hist"] = round(float(macd.iloc[-1] - signal.iloc[-1]), 3)

    if len(closes) >= 6:
        out["mom_5d"] = round(float((closes.iloc[-1] / closes.iloc[-6] - 1) * 100), 2)
    if len(closes) >= 21:
        out["mom_20d"] = round(float((closes.iloc[-1] / closes.iloc[-21] - 1) * 100), 2)

    rets = np.log(closes / closes.shift(1)).dropna()
    if len(rets) >= 10:
        out["daily_drift"] = float(rets.tail(20).mean())
        out["daily_vol"] = float(rets.tail(20).std())

    window = closes.tail(30)
    if len(window) >= 10:
        slope = np.polyfit(np.arange(len(window)), window.values, 1)[0]
        out["trend_slope_pct"] = round(float(slope / window.mean() * 100), 3)

    meta = df.attrs.get("meta", {}) or {}
    low = meta.get("fiftyTwoWeekLow") or float(closes.min())
    high = meta.get("fiftyTwoWeekHigh") or float(closes.max())
    if high > low:
        out["week52_low"], out["week52_high"] = round(float(low), 2), round(float(high), 2)
        out["week52_pos"] = round(float((closes.iloc[-1] - low) / (high - low) * 100), 1)

    if "Volume" in df.columns:
        vol = df["Volume"].dropna().astype(float)
        if len(vol) >= 25:
            base = vol.tail(25).head(20).mean()
            if base > 0:
                out["volume_ratio"] = round(float(vol.tail(5).mean() / base), 2)

    # Advanced indicators from the quant module.
    out.update({f"boll_{k}": v for k, v in quant.bollinger(closes).items()})
    out.update({f"atr_{k}": v for k, v in quant.atr(df).items()})
    stoch = quant.stochastic(df)
    if stoch:
        out["stoch_k"], out["stoch_d"] = stoch["k"], stoch["d"]
    out.update(quant.adx(df))
    out.update(quant.obv(df))
    return out


# ---------------------------------------------------------------------------
# News sentiment
# ---------------------------------------------------------------------------

def score_news(articles: list[dict]) -> tuple[float, str, dict]:
    counts = {"Positive": 0, "Negative": 0, "Neutral": 0}
    for a in articles:
        counts[a.get("sentiment", "Neutral")] = counts.get(a.get("sentiment", "Neutral"), 0) + 1
    total = sum(counts.values())
    if total == 0:
        return 0.0, "Neutral", counts
    score = _clip((counts["Positive"] - counts["Negative"]) / total)
    label = "Positive" if score > 0.15 else "Negative" if score < -0.15 else "Neutral"
    return round(score, 3), label, counts


# ---------------------------------------------------------------------------
# Signal scoring
# ---------------------------------------------------------------------------

def _score_signals(
    tech: dict,
    sentiment_score: float,
    sentiment_label: str,
    analyst: dict | None = None,
) -> list[dict]:
    """Return the flat list of scored signals (each tagged with its pillar)."""
    signals: list[dict] = []

    def add(key, name, score, display):
        score = _clip(score)
        signals.append({
            "key": key, "name": name, "value": display, "score": round(score, 3),
            "weight": SIGNAL_WEIGHTS.get(key, 1.0), "verdict": _verdict(score),
            "pillar": _SIGNAL_PILLAR.get(key, "trend"),
        })

    # --- Trend ---
    if "trend_slope_pct" in tech:
        add("trend", "Price Trend (30d)", tech["trend_slope_pct"] / 0.6, f"{tech['trend_slope_pct']:+.2f}%/day")
    if "sma20" in tech and "sma50" in tech:
        gap = (tech["sma20"] - tech["sma50"]) / tech["sma50"] * 100
        add("sma_cross", "MA Cross 20/50", gap / 3.0,
            f"{'Golden' if gap > 0 else 'Death'} {gap:+.1f}%")
    if "sma200" in tech and tech.get("last_price"):
        gap200 = (tech["last_price"] - tech["sma200"]) / tech["sma200"] * 100
        add("sma200", "Price vs 200-DMA", gap200 / 15.0, f"{gap200:+.1f}%")
    if "adx" in tech:
        strength = min(1.0, tech["adx"] / 40.0)
        direction = 1 if tech.get("plus_di", 0) >= tech.get("minus_di", 0) else -1
        add("adx", "Trend Strength (ADX)", direction * strength,
            f"{tech['adx']:.0f} {'↑' if direction > 0 else '↓'}")

    # --- Momentum ---
    if "mom_20d" in tech:
        add("momentum", "Momentum (20d)", tech["mom_20d"] / 12.0, f"{tech['mom_20d']:+.2f}%")
    if "macd_hist" in tech and tech.get("last_price"):
        add("macd", "MACD Histogram", tech["macd_hist"] / tech["last_price"] * 100 / 0.8,
            f"{tech['macd_hist']:+.3f}")
    if "stoch_k" in tech:
        k = tech["stoch_k"]
        s = -0.3 if k > 85 else 0.3 if k < 15 else (k - 50) / 50 * 0.6
        add("stoch", "Stochastic %K", s, f"{k:.0f}")

    # --- Mean-Reversion ---
    if "rsi" in tech:
        rsi = tech["rsi"]
        if rsi >= 70:
            s = -_clip((rsi - 70) / 20 + 0.3)
        elif rsi <= 30:
            s = _clip((30 - rsi) / 20 + 0.3)
        else:
            s = (rsi - 50) / 40
        add("rsi", "RSI-14", s, f"{rsi:.1f}")
    if "boll_pct_b" in tech:
        pb = tech["boll_pct_b"]
        sq = " · squeeze" if tech.get("boll_squeeze") else ""
        add("bollinger", "Bollinger %B", (0.5 - pb) * 1.5, f"{pb:.2f}{sq}")

    # --- Volume / Flow ---
    if "volume_ratio" in tech:
        add("volume", "Volume Surge", (tech["volume_ratio"] - 1) * 0.8, f"{tech['volume_ratio']:.2f}x avg")
    if "obv_slope_norm" in tech:
        add("obv", "On-Balance Volume", tech["obv_slope_norm"] * 3.0,
            f"{'rising' if tech['obv_slope_norm'] >= 0 else 'falling'}")

    # --- Sentiment ---
    add("sentiment", "News Sentiment", sentiment_score, f"{sentiment_label} ({sentiment_score:+.2f})")

    # --- Valuation / Analyst (optional) ---
    if analyst:
        upside = analyst.get("upside_pct")
        if upside is not None:
            add("analyst_target", "Analyst Target Upside", upside / 25.0, f"{upside:+.1f}% to mean")
        rec_score = analyst.get("rec_score")
        if rec_score is not None:
            add("analyst_rating", "Analyst Consensus", rec_score,
                f"{analyst.get('rec_key', 'n/a')} ({analyst.get('n_analysts', 0)})")
        val = analyst.get("valuation_score")
        if val is not None:
            add("valuation", "Valuation", val, analyst.get("valuation_note", ""))

    return signals


def build_pillars(signals: list[dict]) -> list[dict]:
    """Aggregate scored signals into pillar scores."""
    pillars = []
    for key, name, sig_keys, weight in PILLARS:
        members = [s for s in signals if s["pillar"] == key]
        if not members:
            continue
        tw = sum(s["weight"] for s in members) or 1
        score = sum(s["score"] * s["weight"] for s in members) / tw
        pillars.append({
            "key": key, "name": name, "weight": weight,
            "score": round(_clip(score), 3), "verdict": _verdict(score),
            "signals": members,
        })
    return pillars


# ---------------------------------------------------------------------------
# Recommendation
# ---------------------------------------------------------------------------

_REC_BANDS = [
    (0.45, "Strong Buy", "Buy"), (0.15, "Buy", "Buy"),
    (-0.15, "Hold", "Hold"), (-0.45, "Sell", "Sell"), (-1.01, "Strong Sell", "Sell"),
]


def build_recommendation(signals: list[dict]) -> dict:
    """Blend pillar scores into a rating, confidence and probability split."""
    pillars = build_pillars(signals)
    if not pillars:
        return {"recommendation": "Hold", "action": "Hold", "confidence": 50,
                "composite": 0.0, "probabilities": {"Buy": 33, "Hold": 34, "Sell": 33},
                "agreement": 0, "pillars": []}

    tw = sum(p["weight"] for p in pillars)
    composite = _clip(sum(p["score"] * p["weight"] for p in pillars) / tw)

    probs = _softmax([composite, 0.35 - 0.9 * abs(composite), -composite], temp=0.5)
    prob_map = {"Buy": round(probs[0] * 100), "Hold": round(probs[1] * 100), "Sell": round(probs[2] * 100)}
    prob_map[max(prob_map, key=prob_map.get)] += 100 - sum(prob_map.values())

    recommendation, action = "Hold", "Hold"
    for threshold, rec_label, act in _REC_BANDS:
        if composite >= threshold:
            recommendation, action = rec_label, act
            break

    direction = 1 if composite >= 0 else -1
    considered = [s for s in signals if abs(s["score"]) > 0.05]
    agreeing = sum(1 for s in considered if (s["score"] > 0) == (direction > 0))
    agreement = round(agreeing / (len(considered) or 1) * 100)

    return {
        "recommendation": recommendation, "action": action,
        "confidence": int(prob_map.get(action, max(prob_map.values()))),
        "composite": round(composite, 3),
        "probabilities": prob_map, "agreement": agreement, "pillars": pillars,
    }


# ---------------------------------------------------------------------------
# Analyst data normalisation
# ---------------------------------------------------------------------------

def normalise_analyst(raw: dict, last_price: float | None) -> dict | None:
    """Turn raw Yahoo financialData/keyStats into scored analyst/valuation inputs."""
    if not raw:
        return None
    out: dict = {}
    target = raw.get("target_mean")
    if target and last_price:
        out["target_mean"] = round(float(target), 2)
        out["target_high"] = raw.get("target_high")
        out["target_low"] = raw.get("target_low")
        out["upside_pct"] = round((target / last_price - 1) * 100, 1)
    if raw.get("rec_mean") is not None:
        # Yahoo recommendationMean: 1=Strong Buy … 5=Strong Sell → score in [-1,1].
        out["rec_mean"] = round(float(raw["rec_mean"]), 2)
        out["rec_score"] = round(_clip((3.0 - raw["rec_mean"]) / 2.0), 3)
        out["rec_key"] = (raw.get("rec_key") or "").replace("_", " ").title()
        out["n_analysts"] = raw.get("n_analysts", 0)
    # Lightweight valuation score from forward P/E and PEG.
    pe = raw.get("forward_pe") or raw.get("trailing_pe")
    peg = raw.get("peg")
    if peg:
        out["valuation_score"] = round(_clip((1.0 - peg) * 0.5), 3)
        out["valuation_note"] = f"PEG {peg:.2f}"
    elif pe:
        out["valuation_score"] = round(_clip((25 - pe) / 40), 3)
        out["valuation_note"] = f"P/E {pe:.1f}"
    out["fundamentals"] = {k: raw[k] for k in (
        "trailing_pe", "forward_pe", "peg", "profit_margins", "revenue_growth",
        "earnings_growth", "roe", "debt_to_equity", "market_cap", "dividend_yield",
    ) if raw.get(k) is not None}
    return out or None


# ---------------------------------------------------------------------------
# Risk level + thesis
# ---------------------------------------------------------------------------

def risk_level(risk: dict) -> dict:
    if not risk:
        return {"label": "Unknown", "score": 0}
    vol = risk.get("ann_volatility", 30)
    beta = abs(risk.get("beta", 1.0))
    dd = abs(risk.get("max_drawdown", 20))
    score = 0
    score += 2 if vol > 45 else 1 if vol > 28 else 0
    score += 2 if beta > 1.5 else 1 if beta > 1.1 else 0
    score += 2 if dd > 40 else 1 if dd > 22 else 0
    label = "Low" if score <= 1 else "Moderate" if score <= 3 else "High" if score <= 4 else "Very High"
    return {"label": label, "score": score}


def build_thesis(tech, risk, mc, market_ctx, analyst, sentiment_label, pillars) -> dict:
    bull, bear = [], []

    def pscore(key):
        return next((p["score"] for p in pillars if p["key"] == key), 0.0)

    # Trend / moving averages.
    if tech.get("sma200") and tech.get("last_price"):
        if tech["last_price"] > tech["sma200"] and tech.get("sma50", 0) > tech["sma200"]:
            bull.append("Price holds above both the 50- and 200-day averages — structural uptrend.")
        elif tech["last_price"] < tech["sma200"]:
            bear.append("Price trades below the 200-day average — longer-term trend is down.")
    if tech.get("adx", 0) >= 25:
        (bull if tech.get("plus_di", 0) >= tech.get("minus_di", 0) else bear).append(
            f"Strong directional trend (ADX {tech['adx']:.0f}).")

    if tech.get("mom_20d", 0) >= 6:
        bull.append(f"Positive momentum: {tech['mom_20d']:+.1f}% over the last 20 sessions.")
    elif tech.get("mom_20d", 0) <= -6:
        bear.append(f"Negative momentum: {tech['mom_20d']:+.1f}% over the last 20 sessions.")

    if tech.get("rsi", 50) >= 70:
        bear.append(f"Overbought — RSI {tech['rsi']:.0f}; pullback risk elevated.")
    elif tech.get("rsi", 50) <= 30:
        bull.append(f"Oversold — RSI {tech['rsi']:.0f}; mean-reversion bounce possible.")

    # Relative strength / regime.
    if market_ctx:
        if market_ctx.get("rs_3m", 0) >= 5:
            bull.append(f"Outperforming SPY by {market_ctx['rs_3m']:+.0f}% over 3 months.")
        elif market_ctx.get("rs_3m", 0) <= -5:
            bear.append(f"Lagging SPY by {market_ctx['rs_3m']:+.0f}% over 3 months.")

    # Monte Carlo.
    if mc:
        if mc.get("prob_up", 50) >= 55:
            bull.append(f"Monte Carlo: {mc['prob_up']:.0f}% probability of gains over ~4 weeks.")
        elif mc.get("prob_up", 50) <= 45:
            bear.append(f"Monte Carlo: only {mc['prob_up']:.0f}% probability of gains over ~4 weeks.")

    # Risk.
    if risk:
        if risk.get("sharpe", 0) >= 1.0:
            bull.append(f"Attractive risk-adjusted return (Sharpe {risk['sharpe']:.2f}).")
        elif risk.get("sharpe", 0) <= 0:
            bear.append(f"Poor risk-adjusted return (Sharpe {risk['sharpe']:.2f}).")
        if risk.get("ann_volatility", 0) >= 45:
            bear.append(f"High volatility ({risk['ann_volatility']:.0f}% annualised).")
        if abs(risk.get("beta", 1)) >= 1.5:
            bear.append(f"High beta ({risk['beta']:.1f}) — amplifies market swings.")

    # Analyst / valuation.
    if analyst:
        if analyst.get("upside_pct", 0) >= 8:
            bull.append(f"Trades {analyst['upside_pct']:+.0f}% below the mean analyst target "
                        f"${analyst.get('target_mean')}.")
        elif analyst.get("upside_pct", 0) <= -5:
            bear.append(f"Trades above the mean analyst target (${analyst.get('target_mean')}).")
        if analyst.get("rec_score", 0) >= 0.3:
            bull.append(f"Analyst consensus leans {analyst.get('rec_key', 'buy').lower()} "
                        f"({analyst.get('n_analysts', 0)} analysts).")

    if sentiment_label == "Positive":
        bull.append("News flow is net positive.")
    elif sentiment_label == "Negative":
        bear.append("News flow is net negative.")

    return {"bull": bull[:6], "bear": bear[:6], "risk": risk_level(risk)}


# ---------------------------------------------------------------------------
# Simple forecast (point estimate; Monte Carlo lives in quant)
# ---------------------------------------------------------------------------

def build_forecast(tech: dict, horizon_days: int = 21) -> dict | None:
    price = tech.get("last_price")
    if price is None:
        return None
    drift = tech.get("daily_drift", 0.0)
    vol = tech.get("daily_vol", 0.0)
    trend = tech.get("trend_slope_pct", 0.0) / 100.0
    blended = 0.6 * drift + 0.4 * trend
    projected = max(-40.0, min(40.0, blended * horizon_days * 100))
    band = vol * math.sqrt(horizon_days) * 100 if vol else abs(projected) * 0.5
    return {
        "horizon_days": horizon_days, "projected_move_pct": round(projected, 2),
        "target_price": round(price * (1 + projected / 100), 2),
        "low": round(price * (1 + (projected - band) / 100), 2),
        "high": round(price * (1 + (projected + band) / 100), 2),
        "band_pct": round(band, 2),
    }


# ---------------------------------------------------------------------------
# Event timeline
# ---------------------------------------------------------------------------

def build_timeline(df, calendar_events, articles, max_items: int = 14) -> list[dict]:
    today = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")
    timeline: list[dict] = []
    closes = _closes(df)

    if len(closes) > 1:
        pct = closes.pct_change() * 100
        for date, move in pct[abs(pct) >= 3.5].tail(4).items():
            timeline.append({"date": date.strftime("%Y-%m-%d"), "when": "past", "type": "move",
                             "label": f"{'Rally' if move > 0 else 'Sell-off'} {move:+.1f}%",
                             "detail": f"Close ${closes.loc[date]:.2f}"})

    for ev in (df.attrs.get("events", {}) or {}).get("dividends", {}).values():
        d = datetime.fromtimestamp(ev["date"], tz=timezone.utc).strftime("%Y-%m-%d")
        timeline.append({"date": d, "when": "past", "type": "dividend",
                         "label": f"Dividend ${ev.get('amount', 0):.2f}", "detail": "Paid to shareholders"})

    if articles:
        timeline.append({"date": articles[0]["publishedAt"][:10], "when": "past", "type": "news",
                         "label": "Latest headline", "detail": articles[0]["title"][:90]})

    for ev in calendar_events:
        when = "future" if ev["date"] >= today else "past"
        timeline.append({"date": ev["date"], "when": when, "type": ev.get("type", "event"),
                         "label": ev.get("label", "Event"), "detail": ev.get("detail", "")})

    timeline.sort(key=lambda e: e["date"])
    future = [e for e in timeline if e["when"] == "future"]
    past = [e for e in timeline if e["when"] == "past"]
    return (past[-(max_items - len(future)):] + future) if future else past[-max_items:]
