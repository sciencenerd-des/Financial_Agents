"""Unit tests for Multi-Audience Narrative Generator."""
import pytest
from agents.translation.narrative_generator import NarrativeGenerator


@pytest.fixture
def gen():
    return NarrativeGenerator()


@pytest.fixture
def context():
    return {
        "symbol": "NIFTY",
        "strategy": "bull_call_spread",
        "bias": "bullish",
        "regime": "Trending",
        "net_delta": 250,
        "net_vega": 0.8,
        "margin_utilization": 0.45,
        "daily_pnl": 12000,
        "max_loss": 5000,
        "expected_return": 8000,
        "confidence": 0.72,
        "positions_count": 3,
    }


class TestTrader:

    def test_trader_narrative(self, gen, context):
        n = gen.generate(context, "trader")
        assert n.audience == "trader"
        assert "Bull Call Spread" in n.title
        assert n.detail_level == "high"

    def test_has_rr_ratio(self, gen, context):
        n = gen.generate(context, "trader")
        assert "R:R" in n.body


class TestRiskManager:

    def test_risk_narrative(self, gen, context):
        n = gen.generate(context, "risk_manager")
        assert n.audience == "risk_manager"
        assert "Delta" in n.body or "Δ" in n.summary

    def test_high_margin_warning(self, gen, context):
        context["margin_utilization"] = 0.85
        n = gen.generate(context, "risk_manager")
        assert any("deleverage" in a.lower() or "margin" in a.lower() for a in n.actions)


class TestExecutive:

    def test_executive_narrative(self, gen, context):
        n = gen.generate(context, "executive")
        assert n.audience == "executive"
        assert n.detail_level == "low"
        assert "P&L" in n.body or "P&L" in n.summary or "↑" in n.summary

    def test_negative_pnl_arrow(self, gen, context):
        context["daily_pnl"] = -5000
        n = gen.generate(context, "executive")
        assert "↓" in n.summary


class TestEdgeCases:

    def test_empty_context(self, gen):
        n = gen.generate({}, "trader")
        assert n.audience == "trader"
        assert len(n.title) > 0

    def test_unknown_audience_defaults(self, gen, context):
        n = gen.generate(context, "unknown")
        assert n.audience == "executive"  # falls to else branch
