"""Unit tests for the Independent Option Pricer."""
import pytest
import math

from agents.verification.pricer import OptionPricer


@pytest.fixture
def pricer():
    return OptionPricer()


class TestBlackScholes:

    def test_atm_call_positive(self, pricer):
        r = pricer.black_scholes(100, 100, 30/365, 0.07, 0.20, "call")
        assert r.price > 0

    def test_atm_put_positive(self, pricer):
        r = pricer.black_scholes(100, 100, 30/365, 0.07, 0.20, "put")
        assert r.price > 0

    def test_call_delta_between_0_and_1(self, pricer):
        r = pricer.black_scholes(100, 100, 30/365, 0.07, 0.20, "call")
        assert 0 < r.delta < 1

    def test_put_delta_between_neg1_and_0(self, pricer):
        r = pricer.black_scholes(100, 100, 30/365, 0.07, 0.20, "put")
        assert -1 < r.delta < 0

    def test_put_call_parity(self, pricer):
        """C - P ≈ S - K * exp(-r*T)"""
        S, K, T, r, sigma = 100, 100, 30/365, 0.07, 0.20
        call = pricer.black_scholes(S, K, T, r, sigma, "call")
        put = pricer.black_scholes(S, K, T, r, sigma, "put")
        parity = S - K * math.exp(-r * T)
        assert abs((call.price - put.price) - parity) < 0.01

    def test_gamma_positive(self, pricer):
        r = pricer.black_scholes(100, 100, 30/365, 0.07, 0.20, "call")
        assert r.gamma > 0

    def test_vega_positive(self, pricer):
        r = pricer.black_scholes(100, 100, 30/365, 0.07, 0.20, "call")
        assert r.vega > 0

    def test_zero_expiry_returns_intrinsic(self, pricer):
        r = pricer.black_scholes(110, 100, 0, 0.07, 0.20, "call")
        assert r.price == 10.0

    def test_deep_itm_call(self, pricer):
        r = pricer.black_scholes(150, 100, 30/365, 0.07, 0.20, "call")
        assert r.price > 49  # at least intrinsic
        assert r.delta > 0.95


class TestBinomial:

    def test_converges_to_bs(self, pricer):
        bs = pricer.black_scholes(100, 100, 30/365, 0.07, 0.20, "call")
        bn = pricer.binomial(100, 100, 30/365, 0.07, 0.20, "call", steps=500)
        assert abs(bs.price - bn) < 0.05

    def test_put_converges(self, pricer):
        bs = pricer.black_scholes(100, 100, 30/365, 0.07, 0.20, "put")
        bn = pricer.binomial(100, 100, 30/365, 0.07, 0.20, "put", steps=500)
        assert abs(bs.price - bn) < 0.05

    def test_zero_expiry(self, pricer):
        bn = pricer.binomial(110, 100, 0, 0.07, 0.20, "call")
        assert bn == 10.0


class TestSpreadPricing:

    def test_bull_call_spread(self, pricer):
        legs = [
            {"action": "buy", "instrument": "call", "strike": 100, "quantity": 1},
            {"action": "sell", "instrument": "call", "strike": 110, "quantity": 1},
        ]
        sp = pricer.price_spread(legs, 100, 30/365)
        assert sp.max_loss < 0
        assert sp.max_profit > 0
        assert sp.max_profit > abs(sp.max_loss)  # favorable R:R for ATM spread

    def test_breakeven_exists(self, pricer):
        legs = [
            {"action": "buy", "instrument": "call", "strike": 100, "quantity": 1},
            {"action": "sell", "instrument": "call", "strike": 110, "quantity": 1},
        ]
        sp = pricer.price_spread(legs, 100, 30/365)
        assert len(sp.breakevens) >= 1
