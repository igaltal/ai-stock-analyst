"""
Advanced quantitative analytics.

Everything here is computed deterministically from price history (and an optional
benchmark). It covers three areas a serious desk cares about:

* **Technical indicators** beyond the basics — Bollinger Bands (%B, bandwidth,
  squeeze), ATR, Stochastic oscillator, ADX trend strength, OBV.
* **Risk analytics** — annualised return/volatility, Sharpe, Sortino, maximum
  drawdown, historical Value-at-Risk / CVaR, and beta / alpha / correlation /
  R² against a benchmark (SPY).
* **Monte Carlo simulation** — a seeded geometric-Brownian-motion forecast that
  yields outcome probabilities and percentile price bands.

Seeded RNG keeps the Monte Carlo reproducible: the same inputs always give the
same probabilities, so nothing shown to the user is a random artefact.
"""

from __future__ import annotations

import hashlib
import math

import numpy as np
import pandas as pd

TRADING_DAYS = 252
RISK_FREE_ANNUAL = 0.04  # ~short-term T-bill; used for Sharpe/Sortino


def _series(df: pd.DataFrame, col: str = "Close") -> pd.Series:
    s = df[col]
    if isinstance(s, pd.DataFrame):
        s = s.iloc[:, 0]
    return s.astype(float)


def log_returns(closes: pd.Series) -> pd.Series:
    return np.log(closes / closes.shift(1)).dropna()


# ---------------------------------------------------------------------------
# Technical indicators
# ---------------------------------------------------------------------------

def bollinger(closes: pd.Series, window: int = 20, k: float = 2.0) -> dict:
    if len(closes) < window:
        return {}
    mid = closes.rolling(window).mean()
    sd = closes.rolling(window).std()
    upper, lower = mid + k * sd, mid - k * sd
    last, u, l, m = closes.iloc[-1], upper.iloc[-1], lower.iloc[-1], mid.iloc[-1]
    width = (u - l)
    pct_b = float((last - l) / width) if width else 0.5
    bandwidth = float(width / m) if m else 0.0
    # Squeeze: current bandwidth in the bottom 20% of the last 6 months.
    bw_series = ((upper - lower) / mid).dropna()
    squeeze = bool(len(bw_series) > 20 and bandwidth <= bw_series.tail(126).quantile(0.2))
    return {"pct_b": round(pct_b, 3), "bandwidth": round(bandwidth, 4),
            "squeeze": squeeze, "upper": round(float(u), 2), "lower": round(float(l), 2)}


def atr(df: pd.DataFrame, window: int = 14) -> dict:
    if not {"High", "Low", "Close"}.issubset(df.columns) or len(df) < window + 1:
        return {}
    high, low, close = _series(df, "High"), _series(df, "Low"), _series(df, "Close")
    prev_close = close.shift(1)
    tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    atr_val = tr.rolling(window).mean().iloc[-1]
    return {"atr": round(float(atr_val), 2),
            "atr_pct": round(float(atr_val / close.iloc[-1] * 100), 2) if close.iloc[-1] else 0.0}


def stochastic(df: pd.DataFrame, window: int = 14, smooth: int = 3) -> dict:
    if not {"High", "Low", "Close"}.issubset(df.columns) or len(df) < window + smooth:
        return {}
    high, low, close = _series(df, "High"), _series(df, "Low"), _series(df, "Close")
    ll = low.rolling(window).min()
    hh = high.rolling(window).max()
    rng = (hh - ll).replace(0, np.nan)
    k = 100 * (close - ll) / rng
    d = k.rolling(smooth).mean()
    kv, dv = k.iloc[-1], d.iloc[-1]
    return {"k": round(float(kv), 1) if pd.notna(kv) else 50.0,
            "d": round(float(dv), 1) if pd.notna(dv) else 50.0}


def adx(df: pd.DataFrame, window: int = 14) -> dict:
    """Wilder's ADX (trend strength) with directional indicators."""
    if not {"High", "Low", "Close"}.issubset(df.columns) or len(df) < 2 * window:
        return {}
    high, low, close = _series(df, "High"), _series(df, "Low"), _series(df, "Close")
    up = high.diff()
    down = -low.diff()
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    prev_close = close.shift(1)
    tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    atr_s = tr.ewm(alpha=1 / window, adjust=False).mean()
    plus_di = 100 * pd.Series(plus_dm, index=df.index).ewm(alpha=1 / window, adjust=False).mean() / atr_s.replace(0, np.nan)
    minus_di = 100 * pd.Series(minus_dm, index=df.index).ewm(alpha=1 / window, adjust=False).mean() / atr_s.replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx_val = dx.ewm(alpha=1 / window, adjust=False).mean().iloc[-1]
    return {"adx": round(float(adx_val), 1) if pd.notna(adx_val) else 0.0,
            "plus_di": round(float(plus_di.iloc[-1]), 1) if pd.notna(plus_di.iloc[-1]) else 0.0,
            "minus_di": round(float(minus_di.iloc[-1]), 1) if pd.notna(minus_di.iloc[-1]) else 0.0}


def obv(df: pd.DataFrame) -> dict:
    if "Volume" not in df.columns or len(df) < 20:
        return {}
    close, vol = _series(df, "Close"), _series(df, "Volume")
    direction = np.sign(close.diff().fillna(0))
    obv_series = (direction * vol).cumsum()
    tail = obv_series.tail(20)
    x = np.arange(len(tail))
    slope = np.polyfit(x, tail.values, 1)[0]
    denom = abs(tail.mean()) or 1
    return {"obv_slope_norm": round(float(slope / denom), 4)}


# ---------------------------------------------------------------------------
# Risk analytics
# ---------------------------------------------------------------------------

def max_drawdown(closes: pd.Series) -> float:
    cummax = closes.cummax()
    dd = (closes / cummax - 1.0)
    return round(float(dd.min() * 100), 2)


def compute_risk(df: pd.DataFrame, benchmark_df: pd.DataFrame | None = None) -> dict:
    closes = _series(df).dropna()
    if len(closes) < 30:
        return {}
    rets = log_returns(closes)
    mu_d = float(rets.mean())
    sd_d = float(rets.std())
    ann_ret = (math.exp(mu_d * TRADING_DAYS) - 1) * 100
    ann_vol = sd_d * math.sqrt(TRADING_DAYS) * 100
    rf_d = RISK_FREE_ANNUAL / TRADING_DAYS
    excess = rets - rf_d
    sharpe = (excess.mean() / rets.std() * math.sqrt(TRADING_DAYS)) if rets.std() else 0.0
    downside = rets[rets < 0]
    dvol = downside.std()
    sortino = (excess.mean() / dvol * math.sqrt(TRADING_DAYS)) if dvol and not math.isnan(dvol) else 0.0
    var95 = float(np.percentile(rets, 5) * 100)
    cvar95 = float(rets[rets <= np.percentile(rets, 5)].mean() * 100)

    out = {
        "ann_return": round(ann_ret, 1),
        "ann_volatility": round(ann_vol, 1),
        "sharpe": round(float(sharpe), 2),
        "sortino": round(float(sortino), 2),
        "max_drawdown": max_drawdown(closes),
        "var_95": round(var95, 2),
        "cvar_95": round(cvar95, 2),
        "mu_daily": mu_d,
        "sigma_daily": sd_d,
    }

    if benchmark_df is not None and not benchmark_df.empty:
        bench = _series(benchmark_df).dropna()
        bench_ret = log_returns(bench)
        joined = pd.DataFrame({"a": rets, "b": bench_ret}).dropna()
        if len(joined) >= 30 and joined["b"].var() > 0:
            cov = joined["a"].cov(joined["b"])
            beta = cov / joined["b"].var()
            corr = joined["a"].corr(joined["b"])
            alpha_d = joined["a"].mean() - beta * joined["b"].mean()
            out["beta"] = round(float(beta), 2)
            out["correlation"] = round(float(corr), 2)
            out["r_squared"] = round(float(corr ** 2), 2)
            out["alpha_annual"] = round(float(alpha_d * TRADING_DAYS * 100), 1)
    return out


# ---------------------------------------------------------------------------
# Monte Carlo simulation (GBM)
# ---------------------------------------------------------------------------

def monte_carlo(
    last_price: float,
    mu_daily: float,
    sigma_daily: float,
    horizon: int = 21,
    sims: int = 6000,
    seed_key: str = "",
) -> dict:
    if not last_price or sigma_daily <= 0:
        return {}
    seed = int(hashlib.md5(f"{seed_key}:{last_price:.2f}".encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)

    # Drift per GBM: (mu - 0.5 sigma^2). Cap extreme drift for sanity.
    mu = max(-0.01, min(0.01, mu_daily))
    drift = mu - 0.5 * sigma_daily ** 2
    shocks = rng.normal(0.0, 1.0, size=(sims, horizon))
    log_paths = np.cumsum(drift + sigma_daily * shocks, axis=1)
    price_paths = last_price * np.exp(log_paths)
    finals = price_paths[:, -1]

    pct = lambda p: round(float(np.percentile(finals, p)), 2)
    probs = {
        "prob_up": round(float((finals > last_price).mean() * 100), 1),
        "prob_gain_5": round(float((finals > last_price * 1.05).mean() * 100), 1),
        "prob_gain_10": round(float((finals > last_price * 1.10).mean() * 100), 1),
        "prob_loss_10": round(float((finals < last_price * 0.90).mean() * 100), 1),
    }

    # Percentile bands across the horizon for a fan chart.
    bands = {p: [round(float(v), 2) for v in np.percentile(price_paths, p, axis=0)]
             for p in (5, 25, 50, 75, 95)}
    for p in bands:
        bands[p].insert(0, round(last_price, 2))

    return {
        "horizon": horizon, "sims": sims,
        "expected_price": round(float(finals.mean()), 2),
        "expected_return_pct": round(float((finals.mean() / last_price - 1) * 100), 2),
        "p5": pct(5), "p25": pct(25), "p50": pct(50), "p75": pct(75), "p95": pct(95),
        **probs,
        "bands": bands,
    }


# ---------------------------------------------------------------------------
# Market context (relative strength + regime)
# ---------------------------------------------------------------------------

def market_context(df: pd.DataFrame, benchmark_df: pd.DataFrame | None) -> dict:
    if benchmark_df is None or benchmark_df.empty:
        return {}
    stock = _series(df).dropna()
    bench = _series(benchmark_df).dropna()
    if len(stock) < 25 or len(bench) < 60:
        return {}

    def ret(series, n):
        return (series.iloc[-1] / series.iloc[-n] - 1) * 100 if len(series) > n else 0.0

    rs_1m = ret(stock, 21) - ret(bench, 21)
    rs_3m = ret(stock, 63) - ret(bench, 63)

    sma50 = bench.rolling(50).mean().iloc[-1]
    sma200 = bench.rolling(200).mean().iloc[-1] if len(bench) >= 200 else bench.rolling(min(len(bench), 150)).mean().iloc[-1]
    bench_vol = log_returns(bench).tail(21).std() * math.sqrt(TRADING_DAYS) * 100
    price = bench.iloc[-1]
    if price > sma50 and price > sma200:
        regime = "Risk-On"
    elif price < sma50 and price < sma200:
        regime = "Risk-Off"
    else:
        regime = "Neutral"
    if bench_vol > 25:
        regime += " · High Vol"

    return {
        "benchmark": "SPY",
        "rs_1m": round(float(rs_1m), 1),
        "rs_3m": round(float(rs_3m), 1),
        "regime": regime,
        "benchmark_vol": round(float(bench_vol), 1),
    }
