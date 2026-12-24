# AI Stock Analyst — Equity Intelligence Terminal

A dense, restrained **research terminal** for equities. Enter a ticker and the
system scrapes **live market data**, **real investment headlines**, and
**upcoming corporate events**, then runs a transparent multi-factor intelligence
engine that outputs a rating, a **confidence percentage**, and a **Buy / Hold /
Sell probability distribution** — every number derived from real data, nothing
random.

![Terminal dashboard](docs/dashboard.png)

## What it does

- **Live market scraping** — pulls real OHLCV price history and 52-week ranges
  directly from Yahoo Finance's JSON endpoints (no flaky third-party wrappers),
  with automatic retry/back-off and a synthetic fallback so the UI never breaks.
- **Real investment news** — scrapes live headlines with real publish dates and
  sources from Google News and Yahoo Finance RSS feeds, each tagged with a
  sentiment score. No API key required.
- **Past & upcoming events** — a merged timeline of recent price shocks and
  dividends plus **upcoming earnings and ex-dividend dates** scraped from the
  Yahoo calendar.
- **Multi-factor intelligence engine** — scores signals across six **pillars**
  (Trend, Momentum, Mean-Reversion, Volume/Flow, Sentiment and, when available,
  Valuation/Analyst) into:
  - a rating (Strong Buy → Strong Sell) and an `action` (Buy/Hold/Sell),
  - a **confidence %** and **signal-agreement %**,
  - a **Buy/Hold/Sell probability distribution** (softmax over pillar affinities),
  - an auto-generated **bull / bear thesis** derived from the data.
- **Full technical suite** — RSI, MACD, moving-average cross, price-vs-200-DMA,
  **ADX** trend strength, **Bollinger Bands** (%B + squeeze), **Stochastic**,
  **OBV**, momentum, volume surge.
- **Institutional risk analytics** — annualised return & volatility, **Sharpe**
  and **Sortino** ratios, **maximum drawdown**, historical **VaR/CVaR**, and
  **beta / alpha / correlation vs SPY** (real benchmark data).
- **Monte Carlo simulation** — a seeded 6,000-path geometric-Brownian-motion
  forecast giving P(gain), expected move, 5th–95th-percentile price bands and a
  fan chart. Deterministic: same inputs → same probabilities.
- **Analyst consensus & fundamentals** (best-effort) — mean/high/low price
  targets, consensus rating and analyst count, plus P/E, forward P/E, PEG,
  margins, growth, ROE and more from Yahoo.
- **Market context** — SPY risk-on/off regime and the stock's relative strength
  vs SPY over 1 and 3 months.
- **Claude reasoning layer** (optional) — with an `ANTHROPIC_API_KEY`, Claude
  (`claude-opus-5-6` by default) reads the computed metrics and writes a
  reasoned verdict that weighs bull vs bear, judges risk/reward, and says what
  would change the view — grounded strictly in the numbers, never invented. It
  degrades silently to the deterministic thesis when no key is set.
- **Terminal UI** — a restrained, Bloomberg-grade dark interface (Inter +
  IBM Plex Mono, hairline borders, tabular figures, one accent colour): a live
  scan log, factor-pillar bars, a confidence ring, a stacked Buy/Hold/Sell bar,
  a color-coded signal matrix, a Monte Carlo fan chart, risk & fundamentals
  tiles, an analyst-target scale, a bull/bear thesis, an event timeline, a price
  chart and a live news feed. English UI.
- **Optional GPT narrative** — if an OpenAI key is present the analyst brief is
  written by `gpt-4o-mini`; otherwise a built-in data-driven writer produces the
  same brief from the computed signals.

## Architecture

```
app/models/
  yahoo_client.py     # low-level Yahoo JSON client (prices, profile, calendar, fundamentals)
  news_scraper.py     # RSS news scraping + headline sentiment tagging
  quant.py            # risk analytics, Monte Carlo, beta vs SPY, advanced TA
  claude_reasoner.py  # optional Claude reasoning layer for the thesis
  data_sources.py     # FinancialDataManager: fans across sources, TTL caching
  intelligence.py     # pillars, scoring, probabilities, thesis, forecast, timeline
  stock_analyzer.py   # orchestration + narrative (GPT or local writer)
app/api/stock_routes.py  # Flask POST /api/stock/analyze
ui_theme.py           # design system CSS + HTML component builders
streamlit_app.py      # the terminal UI (works with OR without the Flask API)
```

The intelligence engine is fully deterministic: the same inputs always produce
the same rating, confidence, and probabilities.

## Installation

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

No API keys are required for live prices, news, or events (all scraped from
public feeds). Optionally, copy `.env.example` to `.env` and add:

- `OPENAI_API_KEY` — richer GPT-written analyst brief (optional).
- `ALPHA_VANTAGE_API_KEY` — secondary price/profile provider (optional).
- `NEWS_API_KEY` — extra NewsAPI headline source (optional).

## Usage

**Simplest — just the terminal** (the UI calls the engine in-process, no server
needed):

```bash
streamlit run streamlit_app.py
```

**With the Flask API** (the UI will use it automatically when available):

```bash
make run          # starts the Flask API and the Streamlit UI together
# or individually:
make run-api      # Flask API on :5001
make run-ui       # Streamlit UI
```

### API

`POST /api/stock/analyze` with body `{"ticker": "AAPL"}` returns the full
payload: rating, confidence, probabilities, signal matrix, forecast, timeline,
company profile, price/volume series, and the live news feed.

## Testing

```bash
python -m unittest discover -s tests -v
```

Covers the technical indicators, news sentiment tagging, recommendation math
(probabilities always sum to 100, bounds, direction), forecast structure,
timeline merging, and data-source caching.

## Disclaimer

All percentages are **model-derived from real market data** and are provided for
informational purposes only — **not financial advice**. Markets carry risk;
always do your own research and consult a qualified financial advisor.

## License

[MIT License](LICENSE)
