"""
Stock analysis orchestration.

Fetches real market data, runs the quantitative intelligence engine, and
optionally layers an OpenAI-written narrative on top. Without an OpenAI key the
analyzer still produces a full, data-grounded written summary.
"""

from __future__ import annotations

import json
import logging

import pandas as pd

from app.models import intelligence as intel
from app.models import quant
from app.models.claude_reasoner import ClaudeReasoner
from app.models.data_sources import FinancialDataManager

logger = logging.getLogger(__name__)


class StockAnalyzer:
    """Coordinates data collection, scoring, and narrative generation."""

    def __init__(
        self,
        news_api_key: str = "",
        openai_api_key: str = "",
        alpha_vantage_api_key: str | None = None,
    ) -> None:
        self.openai_api_key = openai_api_key
        self._openai_client = None
        if openai_api_key and openai_api_key != "your_openai_api_key_here":
            try:
                from openai import OpenAI

                self._openai_client = OpenAI(api_key=openai_api_key)
            except Exception as exc:  # noqa: BLE001
                logger.warning("OpenAI client init failed: %s", exc)

        self.data_manager = FinancialDataManager(
            news_api_key=news_api_key,
            alpha_vantage_api_key=alpha_vantage_api_key,
        )
        # Optional Claude-powered reasoning layer for the thesis (needs ANTHROPIC_API_KEY).
        self.reasoner = ClaudeReasoner()

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    def analyze(self, ticker: str, period: str = "1y") -> dict:
        ticker = ticker.upper()
        logger.info("Analyzing %s", ticker)

        company_info = self.data_manager.get_company_info(ticker)
        company_name = company_info.get("name") or ticker
        stock_data = self.data_manager.get_stock_data(ticker, period)
        articles = self.data_manager.get_news(ticker, company_name)
        calendar_events = self.data_manager.get_calendar_events(ticker)
        benchmark = self.data_manager.get_benchmark(period)
        raw_fund = self.data_manager.get_fundamentals(ticker)

        synthetic = bool(stock_data.attrs.get("synthetic"))

        # --- Quantitative engine ---
        tech = intel.compute_technicals(stock_data)
        current_price = tech.get("last_price")

        risk = quant.compute_risk(stock_data, benchmark if not benchmark.empty else None)
        # Prefer a published beta when we have one from fundamentals.
        if raw_fund.get("beta") is not None and "beta" not in risk:
            risk["beta"] = round(float(raw_fund["beta"]), 2)
        market_ctx = quant.market_context(stock_data, benchmark if not benchmark.empty else None)
        monte = quant.monte_carlo(
            current_price or 0, risk.get("mu_daily", 0.0), risk.get("sigma_daily", 0.0),
            seed_key=ticker,
        ) if current_price else {}

        analyst = intel.normalise_analyst(raw_fund, current_price)

        sent_score, sent_label, sent_counts = intel.score_news(articles)
        signals = intel._score_signals(tech, sent_score, sent_label, analyst)
        recommendation = intel.build_recommendation(signals)
        forecast = intel.build_forecast(tech)
        timeline = intel.build_timeline(stock_data, calendar_events, articles)
        thesis = intel.build_thesis(
            tech, risk, monte, market_ctx, analyst, sent_label, recommendation["pillars"]
        )

        # Optional Claude reasoning layer: a synthesised verdict over the metrics.
        claude_view = self.reasoner.reason({
            "ticker": ticker, "company_name": company_name, "current_price": current_price,
            "recommendation": recommendation, "risk": risk, "monte_carlo": monte,
            "analyst": analyst, "thesis": thesis, "market_context": market_ctx,
            "sentiment_label": sent_label,
        })
        if claude_view:
            thesis["claude"] = claude_view

        narrative = self._narrative(
            ticker, company_name, recommendation, signals, forecast, sent_label,
            articles, risk, monte, analyst, market_ctx, thesis,
        )

        # --- Chart series + headline price change ---
        price_data, volume_data = self._series(stock_data)
        price_change = price_change_pct = None
        closes = intel._closes(stock_data)
        if len(closes) > 1:
            # Headline change = last session vs the one before (daily move).
            price_change = round(float(closes.iloc[-1] - closes.iloc[-2]), 2)
            price_change_pct = round(float(price_change / closes.iloc[-2] * 100), 2)

        analysis = {
            "sentiment": sent_label,
            "sentiment_score": sent_score,
            "sentiment_counts": sent_counts,
            "recommendation": recommendation["action"],
            "rating": recommendation["recommendation"],
            "confidence": recommendation["confidence"],
            "composite": recommendation["composite"],
            "agreement": recommendation["agreement"],
            "probabilities": recommendation["probabilities"],
            "summary": narrative["summary"],
            "reasoning": narrative["reasoning"],
        }

        return {
            "ticker": ticker,
            "company_name": company_name,
            "current_price": current_price,
            "price_change": price_change,
            "price_change_pct": price_change_pct,
            "data_quality": "synthetic" if synthetic else "live",
            "analysis": analysis,
            "company_info": company_info,
            "news": articles[:8],
            "signals": signals,
            "pillars": recommendation["pillars"],
            "forecast": forecast,
            "monte_carlo": monte,
            "risk": risk,
            "market_context": market_ctx,
            "analyst": analyst,
            "thesis": thesis,
            "timeline": timeline,
            "calendar_events": calendar_events,
            "price_data": price_data,
            "volume_data": volume_data,
            "technicals": {
                k: tech[k] for k in (
                    "rsi", "sma20", "sma50", "sma200", "macd_hist", "week52_pos",
                    "mom_20d", "adx", "stoch_k", "boll_pct_b", "atr_atr_pct",
                ) if k in tech
            },
            "sma20_series": tech.get("sma20_series", []),
            "sma50_series": tech.get("sma50_series", []),
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _series(df: pd.DataFrame) -> tuple[list[dict], list[dict]]:
        price_data: list[dict] = []
        volume_data: list[dict] = []
        for date, row in df.iterrows():
            d = date.strftime("%Y-%m-%d")
            price_data.append({"date": d, "close": round(float(row["Close"]), 2)})
            if "Volume" in row and not pd.isna(row["Volume"]):
                volume_data.append({"date": d, "volume": int(row["Volume"])})
        return price_data, volume_data

    def _narrative(self, ticker, company_name, rec, signals, forecast, sent_label,
                   articles, risk, monte, analyst, market_ctx, thesis) -> dict:
        if self._openai_client is not None:
            ai = self._openai_narrative(
                ticker, company_name, rec, signals, forecast, articles,
                risk, monte, analyst, market_ctx,
            )
            if ai:
                return ai
        return self._local_narrative(
            company_name, rec, forecast, sent_label, risk, monte, analyst, market_ctx, thesis
        )

    def _openai_narrative(self, ticker, company_name, rec, signals, forecast, articles,
                          risk, monte, analyst, market_ctx) -> dict | None:
        try:
            pillar_lines = "\n".join(
                f"- {p['name']}: {p['score']:+.2f} ({p['verdict']})" for p in rec.get("pillars", [])
            )
            headlines = "\n".join(f"- {a['title']}" for a in articles[:5])
            risk_line = (f"Sharpe {risk.get('sharpe')}, volatility {risk.get('ann_volatility')}%, "
                         f"beta {risk.get('beta')}, max drawdown {risk.get('max_drawdown')}%") if risk else "n/a"
            mc_line = (f"{monte.get('prob_up')}% chance up over ~4 weeks; "
                       f"expected {monte.get('expected_return_pct'):+}%") if monte else "n/a"
            an_line = (f"mean target ${analyst.get('target_mean')} "
                       f"({analyst.get('upside_pct'):+}% upside), consensus {analyst.get('rec_key')}"
                       ) if analyst and analyst.get("target_mean") else "no analyst coverage"
            prompt = (
                f"You are a senior equity analyst. Company: {company_name} ({ticker}).\n"
                f"Quant rating: {rec['recommendation']} — confidence {rec['confidence']}%, "
                f"agreement {rec['agreement']}%, composite {rec['composite']:+.2f}.\n"
                f"Pillars:\n{pillar_lines}\n"
                f"Risk: {risk_line}\nMonte Carlo: {mc_line}\nAnalysts: {an_line}\n"
                f"Market: {market_ctx.get('regime', 'n/a')}, "
                f"relative strength 3m {market_ctx.get('rs_3m', 'n/a')}%\n"
                f"Headlines:\n{headlines}\n\n"
                "Write JSON with 'summary' (3 sentences on the overall picture) and "
                "'reasoning' (3 sentences justifying the rating from the pillars, risk and "
                "analyst/forecast data). Return ONLY the JSON object."
            )
            resp = self._openai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "system", "content": "Respond with valid JSON only."},
                          {"role": "user", "content": prompt}],
                temperature=0.4, max_tokens=450,
            )
            raw = resp.choices[0].message.content.strip()
            start, end = raw.find("{"), raw.rfind("}") + 1
            if start != -1 and end > start:
                data = json.loads(raw[start:end])
                if "summary" in data and "reasoning" in data:
                    return data
        except Exception as exc:  # noqa: BLE001
            logger.warning("OpenAI narrative failed: %s", exc)
        return None

    @staticmethod
    def _local_narrative(company_name, rec, forecast, sent_label, risk, monte,
                         analyst, market_ctx, thesis) -> dict:
        summary = (
            f"{company_name} scores a {rec['recommendation']} rating at {rec['confidence']}% "
            f"confidence, with {rec['agreement']}% of signals aligned and a composite of "
            f"{rec['composite']:+.2f} (−1 to +1). "
        )
        pillars = rec.get("pillars", [])
        if pillars:
            lead_bull = max(pillars, key=lambda p: p["score"])
            lead_bear = min(pillars, key=lambda p: p["score"])
            summary += (f"The {lead_bull['name']} pillar is the strongest positive "
                        f"({lead_bull['score']:+.2f}), while {lead_bear['name']} is the main drag "
                        f"({lead_bear['score']:+.2f}). ")
        if market_ctx:
            summary += (f"The broad market reads {market_ctx.get('regime', 'neutral')} and the stock "
                        f"is running {market_ctx.get('rs_3m', 0):+.0f}% vs SPY over three months. ")

        parts = []
        if risk:
            parts.append(
                f"Risk profile is {thesis['risk']['label'].lower()}: {risk.get('ann_volatility', 0):.0f}% "
                f"annualised volatility, Sharpe {risk.get('sharpe', 0):.2f}, max drawdown "
                f"{risk.get('max_drawdown', 0):.0f}%"
                + (f", beta {risk['beta']:.1f}." if risk.get("beta") is not None else ".")
            )
        if monte:
            parts.append(
                f"A {monte['sims']:,}-path Monte Carlo puts the probability of gains over the next "
                f"~4 weeks at {monte['prob_up']:.0f}%, with a modelled range of "
                f"${monte['p5']}–${monte['p95']} (median ${monte['p50']})."
            )
        if analyst and analyst.get("target_mean"):
            parts.append(
                f"Wall Street's mean target is ${analyst['target_mean']} "
                f"({analyst.get('upside_pct', 0):+.0f}% vs spot) across "
                f"{analyst.get('n_analysts', 0)} analysts."
            )
        parts.append(
            f"Probability split: Buy {rec['probabilities']['Buy']}% / "
            f"Hold {rec['probabilities']['Hold']}% / Sell {rec['probabilities']['Sell']}%."
        )
        return {"summary": summary.strip(), "reasoning": " ".join(parts)}
