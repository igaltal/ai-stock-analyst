"""
AI Stock Analyst — equity intelligence terminal (Streamlit front-end).

Enter a ticker; the app fetches live prices, news flow and corporate events,
runs the quantitative engine, and renders a dense research dashboard: rating and
confidence, a Buy/Hold/Sell probability split, a signal matrix, a short-term
forecast, an event timeline, a price chart and a live news feed. English UI;
every figure is model-derived from real data. Works with or without the API.
"""

import os
import time
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from dotenv import load_dotenv
from plotly.subplots import make_subplots

from ui_theme import (
    CYBER_CSS,
    DIR_COLOR,
    analyst_panel_html,
    claude_thesis_html,
    confidence_ring_html,
    context_bar_html,
    forecast_card_html,
    fundamentals_html,
    header_html,
    monte_carlo_stats_html,
    news_feed_html,
    pillar_breakdown_html,
    probability_bar_html,
    rating_banner_html,
    risk_panel_html,
    scan_terminal_html,
    signal_matrix_html,
    thesis_html,
    timeline_html,
)

load_dotenv()

st.set_page_config(
    page_title="AI Stock Analyst — Terminal",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

API_URL = os.environ.get("API_URL", "http://localhost:5001/api/stock/analyze")

st.markdown(CYBER_CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Data acquisition — API first, in-process engine as fallback
# ---------------------------------------------------------------------------

def fetch_analysis(ticker: str) -> dict:
    try:
        resp = requests.post(
            API_URL, json={"ticker": ticker},
            headers={"Content-Type": "application/json"}, timeout=45,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.exceptions.RequestException:
        pass

    from app.models.stock_analyzer import StockAnalyzer

    analyzer = StockAnalyzer(
        news_api_key=os.environ.get("NEWS_API_KEY", ""),
        openai_api_key=os.environ.get("OPENAI_API_KEY", ""),
        alpha_vantage_api_key=os.environ.get("ALPHA_VANTAGE_API_KEY", ""),
    )
    return analyzer.analyze(ticker)


SCAN_STEPS = [
    ("ok", "Connected to market data endpoints"),
    ("run", "Fetching price history — Yahoo Finance"),
    ("run", "Scanning news feeds — Google News, Yahoo"),
    ("run", "Reading corporate calendar — earnings, dividends"),
    ("run", "Computing signals — RSI, MACD, moving averages, momentum"),
    ("run", "Classifying headline sentiment"),
    ("run", "Solving Buy / Hold / Sell probabilities"),
    ("done", "Report ready"),
]


def run_scan(ticker: str) -> dict:
    placeholder = st.empty()
    lines: list[tuple[str, str]] = []
    data: dict = {}
    for i, step in enumerate(SCAN_STEPS):
        lines.append(step)
        placeholder.markdown(scan_terminal_html(ticker, lines), unsafe_allow_html=True)
        if i == 1 and not data:
            data = fetch_analysis(ticker)
        time.sleep(0.26)
    if not data:
        data = fetch_analysis(ticker)
    time.sleep(0.15)
    placeholder.empty()
    return data


# ---------------------------------------------------------------------------
# Price chart
# ---------------------------------------------------------------------------

def price_chart(data: dict) -> go.Figure:
    price_df = pd.DataFrame(data["price_data"])
    price_df["date"] = pd.to_datetime(price_df["date"])
    volume_df = pd.DataFrame(data.get("volume_data", []))
    has_vol = not volume_df.empty

    up = (data.get("price_change") or 0) >= 0
    line_color = "#2ea043" if up else "#e5484d"
    fill = "rgba(46,160,67,0.06)" if up else "rgba(229,72,77,0.06)"

    fig = make_subplots(
        rows=2 if has_vol else 1, cols=1, shared_xaxes=True,
        row_heights=[0.78, 0.22] if has_vol else [1.0], vertical_spacing=0.03,
    )
    fig.add_trace(
        go.Scatter(x=price_df["date"], y=price_df["close"], mode="lines", name="Price",
                   line=dict(color=line_color, width=1.8), fill="tozeroy", fillcolor=fill),
        row=1, col=1,
    )
    for key, name, col in (("sma20_series", "SMA 20", "#4b93ff"),
                           ("sma50_series", "SMA 50", "#8b97a7")):
        series = data.get(key, [])
        if series and len(series) == len(price_df):
            s = pd.Series(series)
            fig.add_trace(
                go.Scatter(x=price_df["date"].iloc[s.notna().values], y=s.dropna(),
                           mode="lines", name=name,
                           line=dict(color=col, width=1.1, dash="dot")),
                row=1, col=1,
            )
    if has_vol:
        volume_df["date"] = pd.to_datetime(volume_df["date"])
        fig.add_trace(
            go.Bar(x=volume_df["date"], y=volume_df["volume"], name="Volume",
                   marker_color="rgba(139,151,167,0.16)"),
            row=2, col=1,
        )
    axis = dict(showgrid=True, gridcolor="rgba(255,255,255,0.035)", zeroline=False,
                color="#5f6b7a", tickfont=dict(family="IBM Plex Mono", size=10),
                linecolor="rgba(255,255,255,0.06)")
    fig.update_layout(
        height=400, margin=dict(l=0, r=0, t=6, b=0),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=1.09, x=0, font=dict(color="#9aa5b3", size=11),
                    bgcolor="rgba(0,0,0,0)"),
        hovermode="x unified", xaxis=axis, yaxis=axis, xaxis2=axis, yaxis2=axis,
    )
    return fig


def monte_carlo_chart(mc: dict) -> go.Figure | None:
    bands = mc.get("bands") if mc else None
    if not bands:
        return None
    x = list(range(len(bands[50])))
    fig = go.Figure()
    # 5–95 and 25–75 shaded bands around the median path.
    for lo, hi, fill in ((5, 95, "rgba(75,147,255,0.10)"), (25, 75, "rgba(75,147,255,0.18)")):
        fig.add_trace(go.Scatter(x=x, y=bands[hi], mode="lines",
                                 line=dict(width=0), hoverinfo="skip", showlegend=False))
        fig.add_trace(go.Scatter(x=x, y=bands[lo], mode="lines", line=dict(width=0),
                                 fill="tonexty", fillcolor=fill, hoverinfo="skip",
                                 name=f"{lo}–{hi} pct"))
    fig.add_trace(go.Scatter(x=x, y=bands[50], mode="lines", name="Median",
                             line=dict(color="#4b93ff", width=2)))
    axis = dict(showgrid=True, gridcolor="rgba(255,255,255,0.035)", zeroline=False,
                color="#5f6b7a", tickfont=dict(family="IBM Plex Mono", size=10))
    fig.update_layout(
        height=240, margin=dict(l=0, r=0, t=6, b=0),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False, hovermode="x unified",
        xaxis={**axis, "title": dict(text="trading days ahead", font=dict(size=9, color="#5f6b7a"))},
        yaxis=axis,
    )
    return fig


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

for key, default in [("ticker", ""), ("submitted", False), ("watchlist", []),
                     ("last_ticker", ""), ("last_data", None)]:
    st.session_state.setdefault(key, default)

with st.sidebar:
    st.markdown("<div class='sb-mark'>AI Stock Analyst</div>", unsafe_allow_html=True)
    st.markdown(
        f"<div class='sb-clock'>{datetime.now().strftime('%Y-%m-%d · %H:%M')} UTC</div>",
        unsafe_allow_html=True,
    )
    st.markdown("<div class='sb-label'>Watchlist</div>", unsafe_allow_html=True)
    popular = {"AAPL": "Apple", "MSFT": "Microsoft", "NVDA": "NVIDIA",
               "GOOGL": "Alphabet", "AMZN": "Amazon", "TSLA": "Tesla",
               "META": "Meta", "AMD": "AMD"}
    cols = st.columns(2)
    for i, (tick, name) in enumerate(popular.items()):
        if cols[i % 2].button(tick, help=name, use_container_width=True):
            st.session_state.ticker = tick
            st.session_state.submitted = True

    if st.session_state.watchlist:
        st.markdown("<div class='sb-label'>Recent scans</div>", unsafe_allow_html=True)
        for e in reversed(st.session_state.watchlist[-8:]):
            c = DIR_COLOR.get(e["recommendation"], "#8b97a7")
            st.markdown(
                f"<div class='wl' style='border-left-color:{c}'>"
                f"<span class='tk'>{e['ticker']}</span>"
                f"<span class='rc' style='color:{c}'>{e['recommendation']} · {e['confidence']}%</span>"
                f"<span class='pr'>${e['price']:.2f}</span></div>",
                unsafe_allow_html=True,
            )

    st.markdown(
        "<div class='sb-foot'>Model-derived analytics for research only.<br>"
        "Not investment advice.</div>",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Header + command input
# ---------------------------------------------------------------------------

st.markdown(header_html(datetime.now().strftime("%H:%M UTC")), unsafe_allow_html=True)

with st.form("cmd", clear_on_submit=False):
    c1, c2 = st.columns([6, 1])
    with c1:
        ticker_input = st.text_input(
            "cmd", value=st.session_state.ticker, label_visibility="collapsed",
            placeholder="Search a ticker — AAPL, TSLA, NVDA …",
        )
    with c2:
        go_clicked = st.form_submit_button("Analyze", use_container_width=True)
    if go_clicked:
        st.session_state.ticker = ticker_input
        st.session_state.submitted = True


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

def section(title: str) -> None:
    st.markdown(f"<div class='sec-title'>{title}</div>", unsafe_allow_html=True)


def render_dashboard(data: dict) -> None:
    an = data["analysis"]
    action = an["recommendation"]
    ci = data.get("company_info", {})

    entry = {
        "ticker": data["ticker"], "recommendation": action,
        "price": data.get("current_price") or 0, "confidence": an.get("confidence", 0),
    }
    st.session_state.watchlist = [
        e for e in st.session_state.watchlist if e["ticker"] != data["ticker"]
    ] + [entry]

    live = data.get("data_quality") == "live"
    thesis = data.get("thesis") or {}
    risk = data.get("risk") or {}
    mc = data.get("monte_carlo") or {}
    analyst = data.get("analyst") or {}
    market_ctx = data.get("market_context") or {}
    price = data.get("current_price")

    st.markdown(
        rating_banner_html(
            ticker=data["ticker"], company=data["company_name"], rating=an["rating"],
            action=action, confidence=an.get("confidence", 0),
            price=price, change=data.get("price_change"),
            change_pct=data.get("price_change_pct"), live=live,
            sector=ci.get("sector", ""), industry=ci.get("industry", ""),
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        context_bar_html(market_ctx, thesis.get("risk", {}).get("label", ""), live),
        unsafe_allow_html=True,
    )

    # --- Row 1: factor pillars + verdict ---
    left, right = st.columns([2, 1], gap="large")
    with left:
        section("Factor pillars")
        st.markdown(pillar_breakdown_html(data.get("pillars", [])), unsafe_allow_html=True)
        section("Signal matrix")
        st.markdown(signal_matrix_html(data.get("signals", [])), unsafe_allow_html=True)
    with right:
        section("Verdict")
        st.markdown(
            confidence_ring_html(action, an.get("confidence", 0),
                                 an.get("agreement", 0), an.get("composite", 0)),
            unsafe_allow_html=True,
        )
        st.markdown(probability_bar_html(an.get("probabilities", {})), unsafe_allow_html=True)

    # --- Row 2: Monte Carlo ---
    if mc:
        section("Monte Carlo simulation · 6,000 paths")
        mcl, mcr = st.columns([2, 1], gap="large")
        with mcl:
            fan = monte_carlo_chart(mc)
            if fan is not None:
                st.plotly_chart(fan, use_container_width=True, config={"displayModeBar": False})
        with mcr:
            st.markdown(monte_carlo_stats_html(mc), unsafe_allow_html=True)

    # --- Row 3: Investment thesis (Claude reasoning + bull/bear) ---
    section("Investment thesis")
    if thesis.get("claude"):
        st.markdown(claude_thesis_html(thesis["claude"]), unsafe_allow_html=True)
    st.markdown(thesis_html(thesis), unsafe_allow_html=True)

    # --- Row 4: Risk + Analyst / Fundamentals ---
    if risk or analyst:
        rl, rr = st.columns(2, gap="large")
        with rl:
            section("Risk analytics")
            st.markdown(risk_panel_html(risk), unsafe_allow_html=True)
        with rr:
            if analyst and analyst.get("target_mean"):
                section("Analyst consensus")
                st.markdown(analyst_panel_html(analyst, price), unsafe_allow_html=True)
            elif data.get("forecast"):
                section("Forecast")
                st.markdown(forecast_card_html(data["forecast"], price), unsafe_allow_html=True)

    fund = (analyst or {}).get("fundamentals")
    if fund:
        section("Fundamentals")
        st.markdown(fundamentals_html(fund), unsafe_allow_html=True)

    # --- Row 5: Price chart + timeline ---
    section("Price &amp; volume · 1Y")
    st.plotly_chart(price_chart(data), use_container_width=True, config={"displayModeBar": False})

    section("Event timeline")
    st.markdown(timeline_html(data.get("timeline", [])), unsafe_allow_html=True)

    # --- Row 6: brief + news ---
    section("Analyst brief")
    st.markdown(
        f"<div class='card brief'><p>{an['summary']}</p><p class='r'>{an['reasoning']}</p></div>",
        unsafe_allow_html=True,
    )

    section("News flow")
    st.markdown(news_feed_html(data.get("news", [])), unsafe_allow_html=True)

    if ci.get("description"):
        with st.expander("Company overview"):
            meta = " · ".join(filter(None, [
                ci.get("sector"), ci.get("industry"), ci.get("country"),
                f"{ci.get('employees'):,} employees" if ci.get("employees") else "",
            ]))
            st.markdown(f"**{meta}**")
            st.write(ci["description"])
            if ci.get("website"):
                st.markdown(f"[{ci['website']}]({ci['website']})")


if st.session_state.submitted and st.session_state.ticker.strip():
    ticker = st.session_state.ticker.strip().upper()
    # Only scan when the ticker changes; reuse the cached result on reruns
    # (widget clicks, scrolling) so we don't re-scrape needlessly.
    if ticker != st.session_state.last_ticker or st.session_state.last_data is None:
        data = run_scan(ticker)
        st.session_state.last_ticker = ticker
        st.session_state.last_data = data
    else:
        data = st.session_state.last_data
    try:
        if not data or "analysis" not in data:
            st.error("No analysis returned for this ticker.")
        else:
            render_dashboard(data)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Render error: {exc}")
        st.json(data)

elif st.session_state.submitted:
    st.warning("Enter a ticker symbol to run an analysis.")
else:
    st.markdown(
        """
<div class='card landing'>
  <p>Enter a ticker to pull <b>live prices</b>, <b>real news flow</b> and
  <b>upcoming corporate events</b>, then score them through a transparent
  multi-factor engine into a rating, a confidence level and Buy/Hold/Sell odds.</p>
  <div class='lgrid'>
    <div><div class='n'>01</div>Search a ticker and run the analysis</div>
    <div><div class='n'>02</div>Live prices, headlines and earnings dates are pulled</div>
    <div><div class='n'>03</div>RSI, MACD, moving averages, momentum and sentiment are scored</div>
    <div><div class='n'>04</div>You get a rating, confidence and probability split</div>
  </div>
</div>
""",
        unsafe_allow_html=True,
    )

st.markdown(
    "<div class='disclaimer'>All figures are model-derived from real market data and are "
    "for informational purposes only — not investment advice. Markets carry risk; "
    "always do your own research.</div>",
    unsafe_allow_html=True,
)
