"""Unit tests for Plan Generator."""
import pytest
from agents.drafting.plan_generator import PlanGenerator


@pytest.fixture
def gen():
    return PlanGenerator()


@pytest.fixture
def legs():
    return [
        {"action": "buy", "instrument": "call", "strike": 22000, "quantity": 50},
        {"action": "sell", "instrument": "call", "strike": 22200, "quantity": 50},
    ]


class TestPlanGeneration:

    def test_all_sections_present(self, gen, legs):
        p = gen.generate("NIFTY", "bullish", "Bull_Trending", "bull_call_spread",
                         legs, max_loss=5000, risk_budget=10000, expected_return=8000)
        assert p.thesis
        assert p.entry_strategy
        assert len(p.entry_conditions) >= 2
        assert len(p.exit_targets) >= 2
        assert p.stop_loss
        assert p.position_size
        assert len(p.legs) == 2
        assert len(p.execution_notes) >= 2
        assert len(p.monitoring_checklist) >= 3

    def test_risk_reward_ratio(self, gen, legs):
        p = gen.generate("NIFTY", "bullish", "Bull_Trending", "bull_call_spread",
                         legs, max_loss=5000, risk_budget=10000, expected_return=10000)
        assert p.risk_reward_ratio == 2.0

    def test_plan_id_auto_generated(self, gen, legs):
        p = gen.generate("NIFTY", "bearish", "Volatile", "bear_put_spread", legs,
                         max_loss=3000, risk_budget=5000, expected_return=4500)
        assert p.plan_id.startswith("plan-")

    def test_custom_plan_id(self, gen, legs):
        p = gen.generate("NIFTY", "bullish", "Quiet", "iron_condor", legs,
                         max_loss=2000, risk_budget=5000, expected_return=3000,
                         plan_id="custom-123")
        assert p.plan_id == "custom-123"


class TestEdgeCases:

    def test_zero_max_loss(self, gen):
        p = gen.generate("BANKNIFTY", "neutral", "Quiet", "straddle",
                         [], max_loss=0, risk_budget=0, expected_return=0)
        assert p.risk_reward_ratio == 0

    def test_thesis_contains_bias(self, gen, legs):
        p = gen.generate("NIFTY", "bearish", "Volatile", "bear_put_spread",
                         legs, max_loss=5000, risk_budget=10000, expected_return=8000)
        assert "Bearish" in p.thesis

    def test_confidence_in_thesis(self, gen, legs):
        p = gen.generate("NIFTY", "bullish", "Trending", "bull_call_spread",
                         legs, max_loss=5000, risk_budget=10000, expected_return=8000,
                         confidence=0.85)
        assert "85%" in p.thesis
