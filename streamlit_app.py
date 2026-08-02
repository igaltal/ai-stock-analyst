"""
AI Stock Analyst — Cyber Intelligence Terminal.

A dark, neon "hacker terminal" front-end that scans live market data sources,
runs the quantitative intelligence engine, and renders a full recommendation
dashboard: confidence gauge, Buy/Hold/Sell probabilities, a signal matrix,
a short-term forecast, an event timeline (past + upcoming), and a live news
feed. English UI. All figures are model-derived from real data.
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
    forecast_card_html,
    header_html,
    news_feed_html,
    probability_bars_html,
    rating_banner_html,
    scan_terminal_html,
    signal_matrix_html,
    timeline_html,
)

load_dotenv()

st.set_page_config(
    page_title="AI Stock Analyst // Cyber Terminal",
    page_icon="🛰️",
    layout="wide",
    initial_sidebar_state="expanded",
)

API_URL = os.environ.get("API_URL", "http://localhost:5001/api/stock/analyze")

NEON = {"Buy": "#00ff9c", "Hold": "#ffcf3f", "Sell": "#ff3b6b"}

st.markdown(CYBER_CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Data acquisition — API first, in-process engine as fallback
# ---------------------------------------------------------------------------

def fetch_analysis(ticker: str) -> dict:
    """Try the Flask API; fall back to running the analyzer in-process."""
    try:
        resp = requests.post(
            API_URL, json={"ticker": ticker},
            headers={"Content-Type": "application/json"}, timeout=45,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.exceptions.RequestException:
        pass

    # In-process fallback so the terminal works without the API server.
    from app.models.stock_analyzer import StockAnalyzer

    analyzer = StockAnalyzer(
        news_api_key=os.environ.get("NEWS_API_KEY", ""),
        openai_api_key=os.environ.get("OPENAI_API_KEY", ""),
        alpha_vantage_api_key=os.environ.get("ALPHA_VANTAGE_API_KEY", ""),
    )
    return analyzer.analyze(ticker)


SCAN_STEPS = [
    ("[ OK ]", "Establishing encrypted uplink to global market grid"),
    ("[SCAN]", "Pulling price ticks .............. Yahoo Finance v8 chart feed"),
    ("[SCAN]", "Harvesting investment headlines .. Google News + Yahoo RSS"),
    ("[SCAN]", "Querying corporate event calendar  earnings / dividend windows"),
    ("[CALC]", "Signal engine .................... RSI · MACD · MA-Cross · Momentum"),
    ("[CALC]", "Sentiment core ................... NLP headline classification"),
    ("[CALC]", "Probability solver ............... Buy / Hold / Sell distribution"),
    ("[DONE]", "Intelligence report compiled. Rendering dashboard ..."),
]


def run_scan(ticker: str) -> dict:
    """Play the scanning animation while the real fetch runs."""
    placeholder = st.empty()
    lines: list[tuple[str, str]] = []
    data: dict = {}
    for i, (tag, msg) in enumerate(SCAN_STEPS):
        lines.append((tag, msg.replace("....", "...." )))
        placeholder.markdown(scan_terminal_html(ticker, lines), unsafe_allow_html=True)
        # Kick off the real network fetch on the first data step.
        if i == 1 and not data:
            data = fetch_analysis(ticker)
        time.sleep(0.28)
    if not data:
        data = fetch_analysis(ticker)
    time.sleep(0.2)
    placeholder.empty()
    return data


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------

def confidence_gauge(action: str, confidence: int) -> go.Figure:
    color = NEON.get(action, "#00e5ff")
    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=confidence,
            number={"suffix": "%", "font": {"color": color, "size": 46,
                                            "family": "Share Tech Mono, monospace"}},
            gauge={
                "axis": {"range": [0, 100], "tickcolor": "#40506a",
                         "tickfont": {"color": "#6b7a99", "size": 10}},
                "bar": {"color": color, "thickness": 0.28},
                "bgcolor": "rgba(0,0,0,0)",
                "borderwidth": 0,
                "steps": [
                    {"range": [0, 40], "color": "rgba(255,255,255,0.03)"},
                    {"range": [40, 70], "color": "rgba(255,255,255,0.06)"},
                    {"range": [70, 100], "color": "rgba(255,255,255,0.10)"},
                ],
                "threshold": {"line": {"color": color, "width": 3},
                              "thickness": 0.8, "value": confidence},
            },
        )
    )
    fig.update_layout(
        height=230, margin=dict(l=20, r=20, t=30, b=0),
        paper_bgcolor="rgba(0,0,0,0)",
        font={"color": color},
    )
    return fig


def price_chart(data: dict) -> go.Figure:
    price_df = pd.DataFrame(data["price_data"])
    price_df["date"] = pd.to_datetime(price_df["date"])
    volume_df = pd.DataFrame(data.get("volume_data", []))
    has_vol = not volume_df.empty

    up = (data.get("price_change") or 0) >= 0
    line_color = "#00ff9c" if up else "#ff3b6b"
    fill = "rgba(0,255,156,0.08)" if up else "rgba(255,59,107,0.08)"

    fig = make_subplots(
        rows=2 if has_vol else 1, cols=1, shared_xaxes=True,
        row_heights=[0.76, 0.24] if has_vol else [1.0], vertical_spacing=0.04,
    )

    fig.add_trace(
        go.Scatter(
            x=price_df["date"], y=price_df["close"], mode="lines", name="Price",
            line=dict(color=line_color, width=2.2), fill="tozeroy", fillcolor=fill,
        ), row=1, col=1,
    )

    for series_key, name, col in (("sma20_series", "SMA-20", "#00e5ff"),
                                  ("sma50_series", "SMA-50", "#b388ff")):
        series = data.get(series_key, [])
        if series and len(series) == len(price_df):
            s = pd.Series(series)
            fig.add_trace(
                go.Scatter(
                    x=price_df["date"].iloc[s.notna().values], y=s.dropna(),
                    mode="lines", name=name,
                    line=dict(color=col, width=1.3, dash="dot"),
                ), row=1, col=1,
            )

    if has_vol:
        volume_df["date"] = pd.to_datetime(volume_df["date"])
        fig.add_trace(
            go.Bar(x=volume_df["date"], y=volume_df["volume"], name="Volume",
                   marker_color="rgba(0,229,255,0.28)"),
            row=2, col=1,
        )

    axis = dict(showgrid=True, gridcolor="rgba(120,150,200,0.08)", zeroline=False,
                color="#6b7a99", tickfont=dict(family="Share Tech Mono", size=10))
    fig.update_layout(
        height=430, margin=dict(l=0, r=0, t=10, b=0),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=1.08, x=0, font=dict(color="#8a9bbd", size=11)),
        hovermode="x unified",
        xaxis=axis, yaxis={**axis, "title": None},
        xaxis2=axis, yaxis2=axis,
    )
    return fig


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

for key, default in [("ticker", ""), ("submitted", False), ("watchlist", [])]:
    st.session_state.setdefault(key, default)

with st.sidebar:
    st.markdown(
        "<div class='side-brand'>◈ CYBER<span>INTEL</span></div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<div class='side-clock'>◷ {datetime.now().strftime('%Y-%m-%d %H:%M')} UTC</div>",
        unsafe_allow_html=True,
    )

    st.markdown("<div class='side-label'>▚ TARGET REGISTRY</div>", unsafe_allow_html=True)
    popular = {"AAPL": "Apple", "MSFT": "Microsoft", "NVDA": "NVIDIA",
               "GOOGL": "Alphabet", "AMZN": "Amazon", "TSLA": "Tesla",
               "META": "Meta", "AMD": "AMD"}
    cols = st.columns(2)
    for i, (tick, name) in enumerate(popular.items()):
        if cols[i % 2].button(tick, help=name, use_container_width=True):
            st.session_state.ticker = tick
            st.session_state.submitted = True

    if st.session_state.watchlist:
        st.markdown("<div class='side-label'>▚ SCAN HISTORY</div>", unsafe_allow_html=True)
        for entry in reversed(st.session_state.watchlist[-8:]):
            c = NEON.get(entry["recommendation"], "#8a9bbd")
            st.markdown(
                f"<div class='wl-row' style='border-left:3px solid {c}'>"
                f"<b style='color:{c}'>{entry['ticker']}</b> "
                f"<span style='color:{c}'>{entry['recommendation']}</span> "
                f"<span class='wl-price'>${entry['price']:.2f}</span> "
                f"<span class='wl-conf'>{entry['confidence']}%</span></div>",
                unsafe_allow_html=True,
            )

    st.markdown(
        "<div class='side-foot'>Model-derived analytics.<br>Not financial advice.</div>",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Header + command input
# ---------------------------------------------------------------------------

st.markdown(header_html(), unsafe_allow_html=True)

with st.form("cmd", clear_on_submit=False):
    c1, c2 = st.columns([5, 1])
    with c1:
        ticker_input = st.text_input(
            "cmd", value=st.session_state.ticker, label_visibility="collapsed",
            placeholder="root@market:~$  enter ticker  →  AAPL / TSLA / NVDA ...",
        )
    with c2:
        go_clicked = st.form_submit_button("▶ SCAN", use_container_width=True)
    if go_clicked:
        st.session_state.ticker = ticker_input
        st.session_state.submitted = True


# ---------------------------------------------------------------------------
# Main dashboard
# ---------------------------------------------------------------------------

def render_dashboard(data: dict) -> None:
    an = data["analysis"]
    action = an["recommendation"]
    ci = data.get("company_info", {})

    # Persist to scan history.
    entry = {
        "ticker": data["ticker"], "recommendation": action,
        "price": data.get("current_price") or 0, "confidence": an.get("confidence", 0),
    }
    st.session_state.watchlist = [
        e for e in st.session_state.watchlist if e["ticker"] != data["ticker"]
    ] + [entry]

    live = data.get("data_quality") == "live"
    st.markdown(
        rating_banner_html(
            ticker=data["ticker"], company=data["company_name"], rating=an["rating"],
            action=action, confidence=an.get("confidence", 0),
            price=data.get("current_price"), change=data.get("price_change"),
            change_pct=data.get("price_change_pct"), live=live,
            sector=ci.get("sector", ""), industry=ci.get("industry", ""),
        ),
        unsafe_allow_html=True,
    )

    left, right = st.columns([2, 1], gap="large")

    with left:
        st.markdown("<div class='sec-title'>◤ SIGNAL MATRIX</div>", unsafe_allow_html=True)
        st.markdown(signal_matrix_html(data.get("signals", [])), unsafe_allow_html=True)

        st.markdown("<div class='sec-title'>◤ PRICE TELEMETRY</div>", unsafe_allow_html=True)
        st.plotly_chart(price_chart(data), use_container_width=True,
                        config={"displayModeBar": False})

        st.markdown("<div class='sec-title'>◤ EVENT TIMELINE</div>", unsafe_allow_html=True)
        st.markdown(timeline_html(data.get("timeline", [])), unsafe_allow_html=True)

    with right:
        st.markdown("<div class='sec-title'>◤ CONFIDENCE</div>", unsafe_allow_html=True)
        st.plotly_chart(confidence_gauge(action, an.get("confidence", 0)),
                        use_container_width=True, config={"displayModeBar": False})
        st.markdown(
            f"<div class='mini-metric'>SIGNAL AGREEMENT "
            f"<b>{an.get('agreement', 0)}%</b> · COMPOSITE "
            f"<b>{an.get('composite', 0):+.2f}</b></div>",
            unsafe_allow_html=True,
        )

        st.markdown("<div class='sec-title'>◤ PROBABILITY</div>", unsafe_allow_html=True)
        st.markdown(probability_bars_html(an.get("probabilities", {})),
                    unsafe_allow_html=True)

        if data.get("forecast"):
            st.markdown("<div class='sec-title'>◤ FORECAST · ~4 WEEKS</div>",
                        unsafe_allow_html=True)
            st.markdown(forecast_card_html(data["forecast"], data.get("current_price")),
                        unsafe_allow_html=True)

    # Verdict narrative.
    st.markdown("<div class='sec-title'>◤ ANALYST BRIEF</div>", unsafe_allow_html=True)
    st.markdown(
        f"<div class='cyber-card brief'><p>{an['summary']}</p>"
        f"<p class='brief-reason'>{an['reasoning']}</p></div>",
        unsafe_allow_html=True,
    )

    # News feed.
    st.markdown("<div class='sec-title'>◤ LIVE NEWS FEED</div>", unsafe_allow_html=True)
    st.markdown(news_feed_html(data.get("news", [])), unsafe_allow_html=True)

    # Company profile.
    if ci.get("description"):
        with st.expander("▸ COMPANY DOSSIER"):
            meta = " · ".join(
                filter(None, [
                    ci.get("sector"), ci.get("industry"), ci.get("country"),
                    f"{ci.get('employees'):,} employees" if ci.get("employees") else "",
                ])
            )
            st.markdown(f"**{meta}**")
            st.write(ci["description"])
            if ci.get("website"):
                st.markdown(f"[{ci['website']}]({ci['website']})")


if st.session_state.submitted and st.session_state.ticker.strip():
    ticker = st.session_state.ticker.strip().upper()
    data = run_scan(ticker)
    try:
        if not data or "analysis" not in data:
            st.error("Signal lost — no analysis returned for this ticker.")
        else:
            render_dashboard(data)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Render fault: {exc}")
        st.json(data)

elif st.session_state.submitted:
    st.warning("⚠ No target specified. Enter a ticker symbol to begin the scan.")
else:
    st.markdown(
        """
<div class='cyber-card landing'>
  <div class='landing-title'>▚ SYSTEM STANDBY</div>
  <p>This terminal scrapes <b>live market data</b>, <b>real investment headlines</b>,
  and <b>upcoming corporate events</b>, then runs a multi-factor intelligence engine to
  produce a transparent, data-grounded recommendation.</p>
  <div class='landing-grid'>
    <div><span>01</span>Enter a ticker and hit <b>SCAN</b></div>
    <div><span>02</span>Live prices, news &amp; earnings feeds are harvested</div>
    <div><span>03</span>RSI · MACD · MA-Cross · Momentum · Sentiment are scored</div>
    <div><span>04</span>You receive a rating, confidence % and Buy/Hold/Sell odds</div>
  </div>
</div>
""",
        unsafe_allow_html=True,
    )

st.markdown(
    "<div class='disclaimer'>◈ All percentages are model-derived from real market data "
    "and are provided for informational purposes only — <b>not financial advice</b>. "
    "Markets carry risk; always do your own research.</div>",
    unsafe_allow_html=True,
)
