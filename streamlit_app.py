import os
import random
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from dotenv import load_dotenv
from plotly.subplots import make_subplots

load_dotenv()

st.set_page_config(page_title="AI Stock Analyst", page_icon="📈", layout="wide")

API_URL = os.environ.get("API_URL", "http://localhost:5001/api/stock/analyze")

# ---------------------------------------------------------------------------
# i18n strings
# ---------------------------------------------------------------------------

LANGUAGES: dict[str, dict] = {
    "English": {
        "title": "🤖 AI Stock Analyst",
        "subtitle": "AI-powered investment recommendations based on real-time news & technicals",
        "enter_ticker": "Enter Stock Ticker (e.g., AAPL, TSLA, MSFT)",
        "analyze_button": "Analyze",
        "please_enter": "Please enter a stock ticker.",
        "analyzing": "Analyzing {}... Please wait.",
        "api_error": "API Error: {}",
        "connection_error": "Cannot connect to API server: {}",
        "mock_data_warning": "⚠️ Using mock data — API server is not available.",
        "sector": "Sector:", "industry": "Industry:", "country": "Country:",
        "employees": "Employees:", "website": "Website:",
        "current_price": "Current Price", "price_change": "Price Change (30d)",
        "sentiment": "Sentiment", "company_description": "Company Description",
        "price_trend": "Price Trend (Last 30 Days)", "ai_analysis": "AI Analysis",
        "recommendation": "Recommendation:", "summary": "Summary", "reasoning": "Reasoning",
        "recent_news": "Recent News", "no_news": "No recent news articles found.",
        "read_more": "Read more", "how_it_works": "How it works",
        "step1": "1. Enter a stock ticker symbol (e.g., AAPL for Apple Inc.)",
        "step2": "2. Our system fetches the latest news about the company",
        "step3": "3. AI analyzes news sentiment and technical indicators (RSI, SMA)",
        "step4": "4. You receive a clear investment recommendation: Buy, Hold, or Sell",
        "powered_by": "Powered by GPT-4o-mini, real-time market data, and technical analysis",
        "disclaimer": "Disclaimer: This tool is for informational purposes only. It is not financial advice. Always consult a qualified financial advisor before making investment decisions.",
        "footer": "© 2025 AI Stock Analyst | Built with Streamlit, Flask & OpenAI",
        "watchlist": "Watchlist", "technicals": "Technical Indicators",
        "rsi": "RSI-14", "sma20": "SMA-20", "sma50": "SMA-50",
    },
    "Hebrew": {
        "title": "🤖 אנליסט מניות AI",
        "subtitle": "המלצות השקעה מבוססות AI על סמך חדשות ואינדיקטורים טכניים",
        "enter_ticker": "הזן סימול מניה (לדוגמה: AAPL, TSLA, MSFT)",
        "analyze_button": "נתח",
        "please_enter": "אנא הזן סימול מניה.",
        "analyzing": "מנתח את {}... אנא המתן.",
        "api_error": "שגיאת API: {}",
        "connection_error": "לא ניתן להתחבר לשרת ה-API: {}",
        "mock_data_warning": "⚠️ משתמש בנתונים לדוגמה — שרת ה-API אינו זמין.",
        "sector": "סקטור:", "industry": "תעשייה:", "country": "מדינה:",
        "employees": "עובדים:", "website": "אתר:",
        "current_price": "מחיר נוכחי", "price_change": "שינוי מחיר (30 ימים)",
        "sentiment": "סנטימנט", "company_description": "תיאור החברה",
        "price_trend": "מגמת מחיר (30 ימים אחרונים)", "ai_analysis": "ניתוח AI",
        "recommendation": "המלצה:", "summary": "סיכום", "reasoning": "נימוק",
        "recent_news": "חדשות אחרונות", "no_news": "לא נמצאו חדשות.",
        "read_more": "קרא עוד", "how_it_works": "איך זה עובד",
        "step1": "1. הזן סימול מניה",
        "step2": "2. המערכת מביאה חדשות עדכניות",
        "step3": "3. AI מנתח סנטימנט ואינדיקטורים טכניים (RSI, SMA)",
        "step4": "4. אתה מקבל המלצה ברורה: קנה, החזק או מכור",
        "powered_by": "מופעל על ידי GPT-4o-mini ונתוני שוק בזמן אמת",
        "disclaimer": "הצהרה: כלי זה מספק מידע בלבד ואינו ייעוץ פיננסי.",
        "footer": "© 2025 אנליסט מניות AI | נבנה עם Streamlit, Flask ו-OpenAI",
        "watchlist": "רשימת מעקב", "technicals": "אינדיקטורים טכניים",
        "rsi": "RSI-14", "sma20": "SMA-20", "sma50": "SMA-50",
    },
}

# ---------------------------------------------------------------------------
# Mock data generator (used when API is down)
# ---------------------------------------------------------------------------

def generate_mock_data(ticker: str) -> dict:
    dates = pd.date_range(end=pd.Timestamp.now(), periods=60, freq="D")
    base = random.uniform(100, 200)
    closes = [base + i * 0.3 + random.uniform(-5, 5) for i in range(len(dates))]
    volumes = [random.randint(5_000_000, 15_000_000) for _ in dates]

    price_data = [{"date": d.strftime("%Y-%m-%d"), "close": c} for d, c in zip(dates, closes)]
    volume_data = [{"date": d.strftime("%Y-%m-%d"), "volume": v} for d, v in zip(dates, volumes)]

    closes_series = pd.Series(closes)
    sma20 = closes_series.rolling(20).mean().tolist()
    sma50 = closes_series.rolling(50).mean().tolist()

    current_price = closes[-1]
    price_change = closes[-1] - closes[0]
    sentiment = random.choice(["Positive", "Neutral", "Negative"])
    rec_map = {"Positive": "Buy", "Neutral": "Hold", "Negative": "Sell"}

    return {
        "ticker": ticker,
        "company_name": f"{ticker} Inc.",
        "current_price": current_price,
        "price_change": price_change,
        "price_change_pct": (price_change / closes[0]) * 100,
        "analysis": {
            "sentiment": sentiment,
            "recommendation": rec_map[sentiment],
            "reasoning": "Mock analysis — API server unavailable.",
            "summary": f"Mock data for {ticker}.",
        },
        "company_info": {
            "name": f"{ticker} Inc.",
            "sector": random.choice(["Technology", "Finance", "Healthcare"]),
            "industry": "Software",
            "website": f"https://www.{ticker.lower()}.com",
            "description": f"Demo description for {ticker}.",
            "country": "USA",
            "employees": random.randint(1000, 100000),
        },
        "news": [
            {
                "title": f"{ticker} Reports Strong Quarterly Results",
                "description": "Mock article.",
                "source": {"name": "Bloomberg"},
                "url": "#",
                "publishedAt": pd.Timestamp.now().strftime("%Y-%m-%d"),
            }
        ],
        "price_data": price_data,
        "volume_data": volume_data,
        "technicals": {
            "rsi": round(random.uniform(30, 70), 2),
            "sma20": round(closes_series.rolling(20).mean().iloc[-1], 2),
        },
        "sma20_series": sma20,
        "sma50_series": sma50,
    }

# ---------------------------------------------------------------------------
# Chart builder
# ---------------------------------------------------------------------------

def build_price_chart(data: dict, color: str) -> go.Figure:
    price_df = pd.DataFrame(data["price_data"])
    price_df["date"] = pd.to_datetime(price_df["date"])

    volume_df = pd.DataFrame(data.get("volume_data", []))
    has_volume = not volume_df.empty

    fig = make_subplots(
        rows=2 if has_volume else 1,
        cols=1,
        shared_xaxes=True,
        row_heights=[0.75, 0.25] if has_volume else [1.0],
        vertical_spacing=0.03,
    )

    # Price line
    fig.add_trace(
        go.Scatter(
            x=price_df["date"], y=price_df["close"],
            mode="lines", name="Price",
            line=dict(color=color, width=2),
        ),
        row=1, col=1,
    )

    # SMA-20
    sma20 = data.get("sma20_series", [])
    if sma20 and len(sma20) == len(price_df):
        sma20_series = pd.Series(sma20)
        valid = sma20_series.dropna()
        fig.add_trace(
            go.Scatter(
                x=price_df["date"].iloc[sma20_series.notna().values],
                y=valid,
                mode="lines", name="SMA-20",
                line=dict(color="orange", width=1.5, dash="dot"),
            ),
            row=1, col=1,
        )

    # SMA-50
    sma50 = data.get("sma50_series", [])
    if sma50 and len(sma50) == len(price_df):
        sma50_series = pd.Series(sma50)
        valid = sma50_series.dropna()
        fig.add_trace(
            go.Scatter(
                x=price_df["date"].iloc[sma50_series.notna().values],
                y=valid,
                mode="lines", name="SMA-50",
                line=dict(color="purple", width=1.5, dash="dash"),
            ),
            row=1, col=1,
        )

    # Volume bars
    if has_volume:
        volume_df["date"] = pd.to_datetime(volume_df["date"])
        fig.add_trace(
            go.Bar(
                x=volume_df["date"], y=volume_df["volume"],
                name="Volume",
                marker_color="rgba(100, 149, 237, 0.5)",
            ),
            row=2, col=1,
        )
        fig.update_yaxes(title_text="Volume", row=2, col=1)

    fig.update_layout(
        height=480,
        margin=dict(l=0, r=0, t=10, b=0),
        template="plotly_white",
        legend=dict(orientation="h", y=1.05, x=0),
        hovermode="x unified",
        xaxis=dict(showgrid=True, gridcolor="lightgray"),
        yaxis=dict(showgrid=True, gridcolor="lightgray", title_text="Price ($)"),
    )
    return fig

# ---------------------------------------------------------------------------
# Session state init
# ---------------------------------------------------------------------------

for key, default in [("ticker", ""), ("submitted", False), ("watchlist", [])]:
    if key not in st.session_state:
        st.session_state[key] = default

# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

with st.sidebar:
    st.image("https://img.icons8.com/fluency/96/000000/economic-growth.png", width=80)
    language = st.selectbox("Language / שפה", options=list(LANGUAGES.keys()))
    t = LANGUAGES[language]

    st.write(f"**{datetime.now().strftime('%Y-%m-%d %H:%M')}**")

    st.subheader("Popular Stocks")
    popular = {"AAPL": "Apple", "MSFT": "Microsoft", "GOOGL": "Google", "AMZN": "Amazon", "TSLA": "Tesla", "NVDA": "NVIDIA"}
    col1, col2 = st.columns(2)
    for i, (tick, name) in enumerate(popular.items()):
        btn_col = col1 if i % 2 == 0 else col2
        if btn_col.button(f"{tick}", help=name):
            st.session_state.ticker = tick
            st.session_state.submitted = True

    # Watchlist
    if st.session_state.watchlist:
        st.markdown("---")
        st.subheader(t["watchlist"])
        for entry in reversed(st.session_state.watchlist[-10:]):
            rec_emoji = {"Buy": "🟢", "Sell": "🔴", "Hold": "🟡"}.get(entry["recommendation"], "⚪")
            label = f"{rec_emoji} **{entry['ticker']}** — {entry['recommendation']} @ ${entry['price']:.2f}"
            if st.button(label, key=f"wl_{entry['ticker']}_{entry['ts']}"):
                st.session_state.ticker = entry["ticker"]
                st.session_state.submitted = True

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

st.title(t["title"])
st.markdown(f"### {t['subtitle']}")

with st.form("stock_form"):
    ticker_input = st.text_input(t["enter_ticker"], value=st.session_state.ticker)
    submitted = st.form_submit_button(t["analyze_button"], use_container_width=True)
    if submitted:
        st.session_state.ticker = ticker_input
        st.session_state.submitted = True

if st.session_state.submitted and st.session_state.ticker:
    ticker = st.session_state.ticker.upper()

    with st.spinner(t["analyzing"].format(ticker)):
        try:
            response = requests.post(
                API_URL,
                json={"ticker": ticker},
                headers={"Content-Type": "application/json"},
                timeout=30,
            )
            if response.status_code == 200:
                data = response.json()
            else:
                st.error(t["api_error"].format(response.json().get("error", "Unknown error")))
                data = generate_mock_data(ticker)
                st.warning(t["mock_data_warning"])
        except requests.exceptions.RequestException as exc:
            st.error(t["connection_error"].format(str(exc)))
            data = generate_mock_data(ticker)
            st.warning(t["mock_data_warning"])

    try:
        if "price_change_pct" not in data or data["price_change_pct"] is None:
            st.error("Invalid data received from API")
            st.json(data)
            st.stop()

        # Save to watchlist
        current_price = data.get("current_price", 0) or 0
        wl_entry = {
            "ticker": ticker,
            "recommendation": data["analysis"]["recommendation"],
            "price": current_price,
            "ts": datetime.now().isoformat(),
        }
        # Deduplicate by ticker (keep latest)
        st.session_state.watchlist = [e for e in st.session_state.watchlist if e["ticker"] != ticker]
        st.session_state.watchlist.append(wl_entry)

        # Header
        st.markdown(
            f"""<div style="background:#f8f9fa;padding:16px;border-radius:10px;margin-bottom:16px;">
            <h2 style="margin:0">{data['company_name']} ({data['ticker']})</h2>
            </div>""",
            unsafe_allow_html=True,
        )

        col_main, col_side = st.columns([2, 1])

        with col_main:
            # Company info
            if "company_info" in data:
                ci = data["company_info"]
                info_cols = st.columns(2)
                with info_cols[0]:
                    st.write(f"**{t['sector']}** {ci.get('sector', 'N/A')}")
                    st.write(f"**{t['industry']}** {ci.get('industry', 'N/A')}")
                    st.write(f"**{t['country']}** {ci.get('country', 'N/A')}")
                with info_cols[1]:
                    emp = ci.get("employees", 0)
                    st.write(f"**{t['employees']}** {emp:,}" if emp else f"**{t['employees']}** N/A")
                    if ci.get("website"):
                        short = ci["website"].replace("https://", "")
                        st.write(f"**{t['website']}** [{short}]({ci['website']})")

            # Price metrics
            st.markdown("---")
            p1, p2, p3 = st.columns(3)
            p1.metric(t["current_price"], f"${current_price:.2f}")

            change_val = data["price_change"] or 0
            change_pct = data["price_change_pct"] or 0
            delta_color = "inverse" if change_val < 0 else "normal"
            p2.metric(t["price_change"], f"{change_val:+.2f} ({change_pct:+.2f}%)", delta_color=delta_color)

            sentiment = data["analysis"]["sentiment"]
            s_color = {"Positive": "green", "Negative": "red"}.get(sentiment, "orange")
            p3.markdown(f"**{t['sentiment']}**")
            p3.markdown(f"<h3 style='color:{s_color};margin:0'>{sentiment}</h3>", unsafe_allow_html=True)

            # Technical indicators
            techs = data.get("technicals", {})
            if techs:
                st.markdown("---")
                st.subheader(t["technicals"])
                tc = st.columns(len(techs))
                rsi = techs.get("rsi")
                sma20 = techs.get("sma20")
                sma50 = techs.get("sma50")
                idx = 0
                if rsi is not None:
                    rsi_color = "red" if rsi > 70 else ("green" if rsi < 30 else "gray")
                    tc[idx].metric(t["rsi"], f"{rsi:.1f}", delta=("Overbought" if rsi > 70 else "Oversold" if rsi < 30 else "Neutral"), delta_color="inverse" if rsi > 70 else ("normal" if rsi < 30 else "off"))
                    idx += 1
                if sma20 is not None:
                    tc[idx].metric(t["sma20"], f"${sma20:.2f}")
                    idx += 1
                if sma50 is not None:
                    tc[idx].metric(t["sma50"], f"${sma50:.2f}")

            # Company description
            if data.get("company_info", {}).get("description"):
                with st.expander(t["company_description"]):
                    st.write(data["company_info"]["description"])

            # Chart
            st.markdown("---")
            st.subheader(t["price_trend"])
            chart_color = "green" if (data["price_change"] or 0) >= 0 else "red"
            fig = build_price_chart(data, chart_color)
            st.plotly_chart(fig, use_container_width=True)

        with col_side:
            # AI analysis
            rec = data["analysis"]["recommendation"]
            rec_color = {"Buy": "green", "Sell": "red"}.get(rec, "orange")
            st.subheader(t["ai_analysis"])
            st.markdown(f"### {t['recommendation']} <span style='color:{rec_color}'>{rec}</span>", unsafe_allow_html=True)
            st.markdown(f"**{t['summary']}**")
            st.write(data["analysis"]["summary"])
            st.markdown(f"**{t['reasoning']}**")
            st.write(data["analysis"]["reasoning"])

            st.markdown("---")
            # News
            st.subheader(t["recent_news"])
            if not data.get("news"):
                st.info(t["no_news"])
            for article in data.get("news", []):
                st.markdown(f"**{article['title']}**")
                pub = (article.get("publishedAt") or "")[:10]
                src = (article.get("source") or {}).get("name", "")
                if pub or src:
                    st.markdown(f"*{pub}{' — ' + src if src else ''}*")
                if article.get("description"):
                    st.write(article["description"])
                if article.get("url") and article["url"] != "#":
                    st.markdown(f"[{t['read_more']}]({article['url']})")
                st.markdown("---")

    except Exception as exc:
        st.error(f"Error displaying data: {exc}")
        st.json(data)

elif st.session_state.submitted:
    st.warning(t["please_enter"])
else:
    st.markdown(f"""
## {t["how_it_works"]}

{t["step1"]}

{t["step2"]}

{t["step3"]}

{t["step4"]}

*{t["powered_by"]}*
""")
    st.info(t["disclaimer"])

st.markdown("---")
st.markdown(t["footer"])

st.markdown("""
<style>
    .stApp { max-width: 1200px; margin: 0 auto; }
    h1, h2, h3, h4 { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; }
    .stMetric { background-color: #f5f5f5; padding: 10px; border-radius: 5px; }
    .stButton>button { background-color: #007bff; color: white; border-radius: 5px !important; }
    .stButton>button:hover { background-color: #0069d9; color: white; }
</style>
""", unsafe_allow_html=True)
