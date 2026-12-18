"""Unit tests for the Seven-Dimension Audit Pipeline."""
import pytest

from agents.verification.audit_pipeline import AuditPipeline


@pytest.fixture
def pipeline():
    return AuditPipeline()


@pytest.fixture
def clean_plan():
    """A valid plan that should pass all 7 dimensions."""
    return {
        "strategy": "bull_call_spread",
        "bias": "bullish",
        "risk_budget": 10000,
        "max_loss": 5000,
        "expected_return": 8000,
        "legs": [
            {"action": "buy", "instrument": "call", "strike": 22000, "quantity": 50, "delta": 0.35},
            {"action": "sell", "instrument": "call", "strike": 22200, "quantity": 50, "delta": -0.20},
        ],
    }


class TestOverallAudit:

    def test_clean_plan_passes(self, pipeline, clean_plan):
        result = pipeline.run_audit(clean_plan)
        assert result.decision == "pass"
        assert result.overall_score > 0.8

    def test_seven_dimensions_present(self, pipeline, clean_plan):
        result = pipeline.run_audit(clean_plan)
        assert len(result.dimensions) == 7
        names = {d.dimension for d in result.dimensions}
        assert "pricing" in names
        assert "greeks" in names
        assert "risk_reward" in names
        assert "liquidity" in names
        assert "strategy_coherence" in names
        assert "portfolio_fit" in names
        assert "timing" in names


class TestGreeks:

    def test_delta_breach_warns(self, pipeline, clean_plan):
        clean_plan["legs"][0]["delta"] = 10.0
        clean_plan["legs"][0]["quantity"] = 100
        result = pipeline.run_audit(clean_plan, portfolio={"net_delta": 0})
        greeks = next(d for d in result.dimensions if d.dimension == "greeks")
        assert not greeks.passed


class TestRiskReward:

    def test_max_loss_exceeds_budget(self, pipeline, clean_plan):
        clean_plan["max_loss"] = 15000
        result = pipeline.run_audit(clean_plan)
        rr = next(d for d in result.dimensions if d.dimension == "risk_reward")
        assert not rr.passed

    def test_poor_rr_ratio(self, pipeline, clean_plan):
        clean_plan["expected_return"] = 3000
        clean_plan["max_loss"] = 5000
        result = pipeline.run_audit(clean_plan)
        rr = next(d for d in result.dimensions if d.dimension == "risk_reward")
        assert not rr.passed


class TestLiquidity:

    def test_illiquid_strike_warns(self, pipeline, clean_plan):
        market = {"oi_by_strike": {"22000": 100, "22200": 200}}
        result = pipeline.run_audit(clean_plan, market=market)
        liq = next(d for d in result.dimensions if d.dimension == "liquidity")
        assert not liq.passed


class TestCoherence:

    def test_no_legs_fails(self, pipeline, clean_plan):
        clean_plan["legs"] = []
        result = pipeline.run_audit(clean_plan)
        coh = next(d for d in result.dimensions if d.dimension == "strategy_coherence")
        assert not coh.passed

    def test_bullish_all_puts_warns(self, pipeline, clean_plan):
        for leg in clean_plan["legs"]:
            leg["instrument"] = "put"
        result = pipeline.run_audit(clean_plan)
        coh = next(d for d in result.dimensions if d.dimension == "strategy_coherence")
        assert not coh.passed


class TestPortfolioFit:

    def test_high_margin_fails(self, pipeline, clean_plan):
        result = pipeline.run_audit(clean_plan, portfolio={"margin_utilization": 0.95})
        fit = next(d for d in result.dimensions if d.dimension == "portfolio_fit")
        assert not fit.passed


class TestTiming:

    def test_low_dte_warns(self, pipeline, clean_plan):
        result = pipeline.run_audit(clean_plan, market={"tte": 1/365})
        timing = next(d for d in result.dimensions if d.dimension == "timing")
        assert not timing.passed
