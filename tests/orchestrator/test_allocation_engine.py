"""Unit tests for Regime-Based Allocation Engine."""
import pytest
from agents.orchestrator.allocation_engine import AllocationEngine


@pytest.fixture
def engine():
    return AllocationEngine(capital=1_000_000)


class TestRegimeMapping:

    def test_trending_regime(self, engine):
        b = engine.allocate("Bull_Trending")
        assert b.regime_bucket == "trending"
        assert b.max_capital == 600_000

    def test_volatile_regime(self, engine):
        b = engine.allocate("Bull_Volatile")
        assert b.regime_bucket == "volatile"
        assert b.max_capital == 400_000

    def test_quiet_regime(self, engine):
        b = engine.allocate("Range_Quiet")
        assert b.regime_bucket == "quiet"
        assert b.max_capital == 500_000

    def test_unknown_defaults_to_quiet(self, engine):
        b = engine.allocate("Unknown_Regime")
        assert b.regime_bucket == "quiet"


class TestBudgetCalculation:

    def test_remaining_capital(self, engine):
        b = engine.allocate("Bull_Trending", current_deployed=200_000)
        assert b.remaining_capital == 400_000

    def test_remaining_slots(self, engine):
        b = engine.allocate("Bull_Trending", current_positions=3)
        assert b.remaining_slots == 2

    def test_over_deployed_clamps_to_zero(self, engine):
        b = engine.allocate("Bull_Trending", current_deployed=700_000)
        assert b.remaining_capital == 0

    def test_delta_exposure(self, engine):
        b = engine.allocate("Bull_Trending")
        assert b.max_delta_exposure == 400_000  # 40% of 1M

    def test_dte_range(self, engine):
        b = engine.allocate("Bull_Volatile")
        assert b.preferred_dte_range == (7, 30)
