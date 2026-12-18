"""Unit tests for Three-Phase Adjustment Protocol."""
import pytest
from agents.orchestrator.adjustment_protocol import AdjustmentProtocol


@pytest.fixture
def protocol():
    return AdjustmentProtocol()


@pytest.fixture
def positions():
    return {
        "p1": {"strategy": "iron_condor", "symbol": "NIFTY"},
        "p2": {"strategy": "bull_call_spread", "symbol": "BANKNIFTY"},
    }


class TestPhase1:

    def test_closes_incompatible(self, protocol, positions):
        """iron_condor is quiet-only; moving to volatile should close it."""
        plan = protocol.generate_adjustments("Range_Quiet", "Bull_Volatile", positions)
        phase1 = [a for a in plan.actions if a.phase == 1]
        closed_ids = [a.plan_id for a in phase1]
        assert "p1" in closed_ids  # iron_condor incompatible with volatile

    def test_keeps_compatible(self, protocol, positions):
        plan = protocol.generate_adjustments("Range_Quiet", "Bull_Volatile", positions)
        phase1_ids = {a.plan_id for a in plan.actions if a.phase == 1}
        assert "p2" not in phase1_ids  # bull_call_spread is compatible with volatile


class TestPhase2:

    def test_hedge_on_large_delta(self, protocol, positions):
        snapshot = {"net_delta": 500}
        plan = protocol.generate_adjustments("Range_Quiet", "Bull_Trending", positions, snapshot)
        phase2 = [a for a in plan.actions if a.phase == 2]
        assert len(phase2) >= 1
        assert "hedge" in phase2[0].action

    def test_no_hedge_on_small_delta(self, protocol, positions):
        snapshot = {"net_delta": 50}
        plan = protocol.generate_adjustments("Range_Quiet", "Bull_Trending", positions, snapshot)
        phase2 = [a for a in plan.actions if a.phase == 2]
        assert len(phase2) == 0


class TestPhase3:

    def test_always_has_redeployment(self, protocol, positions):
        plan = protocol.generate_adjustments("Range_Quiet", "Bull_Volatile", positions)
        phase3 = [a for a in plan.actions if a.phase == 3]
        assert len(phase3) >= 1
        assert "open" in phase3[0].action


class TestPlanStructure:

    def test_counts_match(self, protocol, positions):
        plan = protocol.generate_adjustments("Range_Quiet", "Bull_Volatile", positions)
        assert plan.phase1_count == len([a for a in plan.actions if a.phase == 1])
        assert plan.phase2_count == len([a for a in plan.actions if a.phase == 2])
        assert plan.phase3_count == len([a for a in plan.actions if a.phase == 3])

    def test_urgency_ordering(self, protocol, positions):
        plan = protocol.generate_adjustments("Range_Quiet", "Bull_Volatile", positions)
        for a in plan.actions:
            if a.phase == 1:
                assert a.urgency == "immediate"
            elif a.phase == 3:
                assert a.urgency == "planned"
