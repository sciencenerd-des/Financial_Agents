"""
Multi-Audience Narrative Generator.

Template-based formatting that tailors output for three audiences:
trader (technical), risk_manager (invariants/exposure), executive (P&L summary).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


AUDIENCE_PROFILES = {
    "trader": {
        "label": "Trader",
        "focus": ["greeks", "strategy", "strikes", "entry_exit"],
        "detail_level": "high",
    },
    "risk_manager": {
        "label": "Risk Manager",
        "focus": ["invariants", "exposure", "margin", "stress"],
        "detail_level": "high",
    },
    "executive": {
        "label": "Executive / CXO",
        "focus": ["pnl", "summary", "outlook"],
        "detail_level": "low",
    },
}


@dataclass
class Narrative:
    """Formatted narrative output."""
    audience: str
    title: str
    summary: str
    body: str
    actions: list[str]
    detail_level: str


class NarrativeGenerator:
    """Generate audience-specific narratives without LLM dependency."""

    def generate(
        self,
        context: dict[str, Any],
        audience: str = "trader",
    ) -> Narrative:
        """
        Generate narrative for a given audience.

        context keys (all optional):
          symbol, strategy, bias, regime, net_delta, net_vega, margin_utilization,
          daily_pnl, max_loss, expected_return, confidence, findings, stress_worst,
          positions_count
        """
        profile = AUDIENCE_PROFILES.get(audience, AUDIENCE_PROFILES["trader"])
        symbol = context.get("symbol", "Portfolio")
        strategy = context.get("strategy", "N/A")
        regime = context.get("regime", "Unknown")

        if audience == "trader":
            return self._trader_narrative(context, profile, symbol, strategy, regime)
        elif audience == "risk_manager":
            return self._risk_narrative(context, profile, symbol)
        else:
            return self._executive_narrative(context, profile, symbol)

    def _trader_narrative(self, ctx: dict, profile: dict, symbol: str, strategy: str, regime: str) -> Narrative:
        bias = ctx.get("bias", "neutral")
        confidence = ctx.get("confidence", 0)
        max_loss = ctx.get("max_loss", 0)
        expected_return = ctx.get("expected_return", 0)

        title = f"{symbol} — {strategy.replace('_', ' ').title()}"
        summary = f"{bias.title()} bias in {regime} regime | Confidence: {confidence:.0%}"

        lines = [
            f"**Strategy**: {strategy.replace('_', ' ').title()}",
            f"**Bias / Regime**: {bias} / {regime}",
            f"**Max Loss**: ₹{max_loss:,.0f} | **Target**: ₹{expected_return:,.0f}",
            f"**R:R Ratio**: {expected_return / max_loss:.1f}x" if max_loss > 0 else "",
        ]
        body = "\n".join(l for l in lines if l)

        actions = [
            f"Monitor {regime} regime for invalidation",
            "Check bid-ask spread before entry",
            "Set alerts for stop-loss levels",
        ]

        return Narrative(audience="trader", title=title, summary=summary,
                        body=body, actions=actions, detail_level=profile["detail_level"])

    def _risk_narrative(self, ctx: dict, profile: dict, symbol: str) -> Narrative:
        net_delta = ctx.get("net_delta", 0)
        net_vega = ctx.get("net_vega", 0)
        margin = ctx.get("margin_utilization", 0)
        findings = ctx.get("findings", [])
        stress = ctx.get("stress_worst", "N/A")

        title = f"Risk Report — {symbol}"
        summary = f"Δ={net_delta:.0f} | Vega={net_vega:.2f} | Margin={margin:.0%}"

        lines = [
            f"**Net Delta**: {net_delta:.0f}",
            f"**Net Vega**: {net_vega:.2f}",
            f"**Margin Utilization**: {margin:.0%}",
            f"**Worst Stress Scenario**: {stress}",
        ]
        if findings:
            lines.append(f"**Audit Findings**: {'; '.join(str(f) for f in findings[:3])}")

        body = "\n".join(lines)
        actions = ["Review invariant compliance", "Check stress test results"]
        if margin > 0.7:
            actions.insert(0, "⚠️ Consider deleveraging — margin above 70%")

        return Narrative(audience="risk_manager", title=title, summary=summary,
                        body=body, actions=actions, detail_level=profile["detail_level"])

    def _executive_narrative(self, ctx: dict, profile: dict, symbol: str) -> Narrative:
        daily_pnl = ctx.get("daily_pnl", 0)
        positions = ctx.get("positions_count", 0)
        confidence = ctx.get("confidence", 0)

        title = f"Daily Summary — {symbol}"
        summary = f"P&L: {'↑' if daily_pnl >= 0 else '↓'} ₹{abs(daily_pnl):,.0f} | {positions} active positions"

        lines = [
            f"**Daily P&L**: ₹{daily_pnl:,.0f}",
            f"**Active Positions**: {positions}",
            f"**System Confidence**: {confidence:.0%}",
        ]
        body = "\n".join(lines)
        actions = ["Review daily report", "Approve pending workflows"]

        return Narrative(audience="executive", title=title, summary=summary,
                        body=body, actions=actions, detail_level=profile["detail_level"])
