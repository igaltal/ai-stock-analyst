"""
Claude-powered reasoning layer for the investment thesis.

The quantitative engine produces hard numbers and a deterministic bull/bear
bullet list. This module hands those numbers to Claude (via the official
Anthropic SDK) and asks for a *reasoned synthesis* — a balanced verdict that
weighs the evidence, names the key risk, and says what would change the view.

It is strictly optional and fully grounded:

* No ``ANTHROPIC_API_KEY`` (or ``ANTHROPIC_AUTH_TOKEN``) → disabled; the app
  falls back to the deterministic thesis.
* The prompt forbids inventing facts — Claude may reason only from the metrics
  it is given — and any failure (network, refusal, bad JSON) degrades silently.

Model defaults to ``claude-opus-5-6`` and is overridable via ``ANTHROPIC_MODEL``.
"""

from __future__ import annotations

import json
import logging
import os

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "claude-opus-5-6"

_SYSTEM = (
    "You are a senior quantitative equity analyst writing a desk note. "
    "You are given a JSON object of computed metrics for one stock: a rating, "
    "factor-pillar scores, risk analytics, a Monte Carlo result, analyst "
    "consensus (when present), market context, and a deterministic list of "
    "bull and bear points. Reason ONLY from these numbers — never invent "
    "prices, events, fundamentals, or news that are not in the input. Weigh the "
    "bull case against the bear case, judge the risk/reward honestly, and be "
    "willing to disagree in emphasis with the mechanical rating when the risk "
    "metrics warrant caution. Keep it concrete and specific, cite the figures, "
    "and avoid hype. This is analysis for research, not personal financial "
    "advice. Respond with ONLY a JSON object, no prose around it."
)


def is_available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def _build_payload(ctx: dict) -> dict:
    """Trim the analysis to the fields worth reasoning over (keeps tokens low)."""
    rec = ctx.get("recommendation", {})
    risk = ctx.get("risk", {})
    mc = ctx.get("monte_carlo", {})
    analyst = ctx.get("analyst") or {}
    thesis = ctx.get("thesis", {})
    return {
        "ticker": ctx.get("ticker"),
        "company": ctx.get("company_name"),
        "price": ctx.get("current_price"),
        "rating": rec.get("recommendation"),
        "action": rec.get("action"),
        "confidence_pct": rec.get("confidence"),
        "composite_score": rec.get("composite"),
        "pillars": {p["name"]: p["score"] for p in rec.get("pillars", [])},
        "risk": {k: risk.get(k) for k in (
            "sharpe", "sortino", "ann_return", "ann_volatility", "max_drawdown",
            "var_95", "beta", "alpha_annual") if risk.get(k) is not None},
        "risk_level": thesis.get("risk", {}).get("label"),
        "monte_carlo": {k: mc.get(k) for k in (
            "prob_up", "expected_return_pct", "p5", "p50", "p95",
            "prob_gain_5", "prob_loss_10") if mc.get(k) is not None},
        "analyst": {k: analyst.get(k) for k in (
            "target_mean", "upside_pct", "rec_key", "n_analysts") if analyst.get(k) is not None},
        "market_context": ctx.get("market_context", {}),
        "news_sentiment": ctx.get("sentiment_label"),
        "deterministic_bull": thesis.get("bull", []),
        "deterministic_bear": thesis.get("bear", []),
    }


class ClaudeReasoner:
    """Lazily-constructed Anthropic client that synthesises a reasoned thesis."""

    def __init__(self, model: str | None = None) -> None:
        self.model = model or os.environ.get("ANTHROPIC_MODEL", _DEFAULT_MODEL)
        self._client = None

    def _client_or_none(self):
        if self._client is not None:
            return self._client
        if not is_available():
            return None
        try:
            import anthropic

            self._client = anthropic.Anthropic()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Anthropic client init failed: %s", exc)
            return None
        return self._client

    def reason(self, ctx: dict) -> dict | None:
        """Return ``{verdict, narrative, stance}`` from Claude, or None on failure."""
        client = self._client_or_none()
        if client is None:
            return None

        payload = _build_payload(ctx)
        prompt = (
            "Metrics:\n```json\n" + json.dumps(payload, indent=2) + "\n```\n\n"
            "Return a JSON object with exactly these keys:\n"
            '  "stance": one of "Constructive", "Balanced", "Cautious" — your '
            "overall lean after weighing the evidence;\n"
            '  "verdict": a single sentence (max 30 words) stating the bottom line '
            "and the single most important reason;\n"
            '  "narrative": 3–5 sentences of reasoning that weigh the bull case '
            "against the bear case, judge risk/reward using the risk metrics and "
            "Monte Carlo odds, and state what would change your view. Cite "
            "specific figures from the metrics."
        )
        try:
            resp = client.with_options(timeout=40.0).messages.create(
                model=self.model,
                max_tokens=3000,
                system=_SYSTEM,
                output_config={"effort": "low"},
                messages=[{"role": "user", "content": prompt}],
            )
            if getattr(resp, "stop_reason", None) == "refusal":
                logger.warning("Claude reasoner refused the request")
                return None
            text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
            data = self._extract_json(text)
            if data and data.get("verdict") and data.get("narrative"):
                data["model"] = getattr(resp, "model", self.model)
                data.setdefault("stance", "Balanced")
                return data
        except Exception as exc:  # noqa: BLE001
            logger.warning("Claude reasoner call failed: %s", exc)
        return None

    @staticmethod
    def _extract_json(text: str) -> dict | None:
        if not text:
            return None
        start, end = text.find("{"), text.rfind("}") + 1
        if start == -1 or end <= start:
            return None
        try:
            return json.loads(text[start:end])
        except json.JSONDecodeError:
            return None
