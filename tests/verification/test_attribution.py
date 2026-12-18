"""Unit tests for P&L Attribution."""
import pytest
from agents.verification.attribution import PnLAttribution


@pytest.fixture
def attr():
    return PnLAttribution()


@pytest.fixture
def bull_spread():
    return [
        {"action": "buy", "instrument": "call", "strike": 22000, "quantity": 50},
        {"action": "sell", "instrument": "call", "strike": 22200, "quantity": 50},
    ]


class TestDecomposition:

    def test_components_sum_to_total(self, attr, bull_spread):
        r = attr.decompose(bull_spread, 22000, 22100, 0.18, 0.18, 7/365, 5/365)
        components_sum = r.delta_pnl + r.gamma_pnl + r.theta_pnl + r.vega_pnl + r.residual_pnl
        assert abs(r.total_pnl - components_sum) < 0.1

    def test_spot_up_positive_delta_pnl(self, attr, bull_spread):
        r = attr.decompose(bull_spread, 22000, 22200, 0.18, 0.18, 7/365, 7/365)
        assert r.delta_pnl > 0  # bull spread gains on up

    def test_spot_down_negative_delta_pnl(self, attr, bull_spread):
        r = attr.decompose(bull_spread, 22000, 21800, 0.18, 0.18, 7/365, 7/365)
        assert r.delta_pnl < 0

    def test_time_decay_theta(self, attr, bull_spread):
        r = attr.decompose(bull_spread, 22000, 22000, 0.18, 0.18, 7/365, 2/365)
        assert r.theta_pnl != 0  # should have some theta component

    def test_iv_change_vega(self, attr, bull_spread):
        r = attr.decompose(bull_spread, 22000, 22000, 0.18, 0.25, 7/365, 7/365)
        assert r.vega_pnl != 0

    def test_no_change_zero_pnl(self, attr, bull_spread):
        r = attr.decompose(bull_spread, 22000, 22000, 0.18, 0.18, 7/365, 7/365)
        assert abs(r.total_pnl) < 0.1


class TestEdgeCases:

    def test_single_leg(self, attr):
        legs = [{"action": "buy", "instrument": "call", "strike": 100, "quantity": 1}]
        r = attr.decompose(legs, 100, 105, 0.20, 0.20, 30/365, 28/365)
        assert r.total_pnl > 0  # call gains on spot up

    def test_empty_legs(self, attr):
        r = attr.decompose([], 100, 110, 0.2, 0.2, 30/365, 28/365)
        assert r.total_pnl == 0
