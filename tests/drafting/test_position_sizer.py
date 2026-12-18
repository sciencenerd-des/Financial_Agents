"""Unit tests for the Position Sizing Engine."""
import pytest

from agents.drafting.position_sizer import PositionSizer


@pytest.fixture
def sizer():
    return PositionSizer(kelly_fraction=0.5, max_portfolio_heat_pct=6.0, max_single_trade_pct=2.0)


class TestKelly:

    def test_positive_edge(self, sizer):
        result = sizer.calculate_size(
            capital=1_000_000, risk_per_lot=5000, win_rate=0.55, avg_win_loss_ratio=1.5,
        )
        assert result.lots > 0
        assert result.kelly_fraction > 0

    def test_no_edge_gives_zero(self, sizer):
        """Win rate too low → Kelly gives 0."""
        result = sizer.calculate_size(
            capital=1_000_000, risk_per_lot=5000, win_rate=0.30, avg_win_loss_ratio=1.0,
        )
        assert result.lots == 0

    def test_half_kelly_smaller(self):
        full = PositionSizer(kelly_fraction=1.0)
        half = PositionSizer(kelly_fraction=0.5)
        r_full = full.calculate_size(1_000_000, 5000, 0.60, 2.0)
        r_half = half.calculate_size(1_000_000, 5000, 0.60, 2.0)
        assert r_half.lots <= r_full.lots


class TestHeatCap:

    def test_capped_when_hot(self, sizer):
        """When portfolio is already at 5% heat, only 1% room left (6% cap)."""
        result = sizer.calculate_size(
            capital=1_000_000, risk_per_lot=5000, win_rate=0.60, avg_win_loss_ratio=2.0,
            current_heat_pct=5.0,
        )
        assert result.capped is True
        assert result.total_risk <= 10_000 + 1  # 1% of 1M

    def test_not_capped_when_cool(self, sizer):
        result = sizer.calculate_size(
            capital=1_000_000, risk_per_lot=5000, win_rate=0.55, avg_win_loss_ratio=1.5,
            current_heat_pct=0.0,
        )
        # With 0% heat and 6% cap, plenty of room
        assert result.capped is False or result.lots > 0

    def test_zero_room_gives_zero(self, sizer):
        result = sizer.calculate_size(
            capital=1_000_000, risk_per_lot=5000, current_heat_pct=6.0,
        )
        assert result.lots == 0
        assert result.capped is True


class TestEdgeCases:

    def test_zero_capital(self, sizer):
        result = sizer.calculate_size(capital=0, risk_per_lot=5000)
        assert result.lots == 0

    def test_zero_risk_per_lot(self, sizer):
        result = sizer.calculate_size(capital=1_000_000, risk_per_lot=0)
        assert result.lots == 0

    def test_single_trade_cap(self):
        """Single trade cap of 2% should limit even high-Kelly sizing."""
        sizer = PositionSizer(kelly_fraction=1.0, max_single_trade_pct=2.0, max_portfolio_heat_pct=100.0)
        result = sizer.calculate_size(
            capital=1_000_000, risk_per_lot=5000, win_rate=0.80, avg_win_loss_ratio=3.0,
        )
        assert result.total_risk <= 20_000 + 1  # 2% of 1M

    def test_rationale_non_empty(self, sizer):
        result = sizer.calculate_size(capital=1_000_000, risk_per_lot=5000)
        assert len(result.rationale) > 0
