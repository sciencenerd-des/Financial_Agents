"""Unit tests for the Strike Selector."""
import pytest
import numpy as np

from agents.drafting.strike_selector import StrikeSelector


@pytest.fixture
def selector():
    return StrikeSelector(min_oi=500)


@pytest.fixture
def chain():
    """Synthetic option chain for NIFTY-like index."""
    spot = 22000.0
    strikes = [21600, 21700, 21800, 21900, 22000, 22100, 22200, 22300, 22400]
    ivs = [0.18, 0.17, 0.16, 0.155, 0.15, 0.155, 0.16, 0.17, 0.18]
    oi = [2000, 5000, 8000, 12000, 20000, 15000, 10000, 6000, 3000]
    return {"spot": spot, "strikes": strikes, "ivs": ivs, "oi": oi}


class TestSingleStrike:

    def test_selects_valid_strike(self, selector, chain):
        choice = selector.select_strike(
            spot=chain["spot"], strikes=chain["strikes"],
            ivs=chain["ivs"], oi=chain["oi"],
            target_delta=0.30, is_call=True,
        )
        assert choice.strike in chain["strikes"]
        assert choice.oi >= 500

    def test_atm_fallback_on_illiquid(self):
        sel = StrikeSelector(min_oi=999999)  # impossibly high
        choice = sel.select_strike(
            spot=100, strikes=[95, 100, 105],
            ivs=[0.2, 0.2, 0.2], oi=[10, 10, 10],
            target_delta=0.50, is_call=True,
        )
        assert choice.strike == 100  # ATM fallback
        assert "fallback" in choice.reason.lower()

    def test_put_selection(self, selector, chain):
        choice = selector.select_strike(
            spot=chain["spot"], strikes=chain["strikes"],
            ivs=chain["ivs"], oi=chain["oi"],
            target_delta=0.30, is_call=False,
        )
        assert choice.estimated_delta < 0  # puts have negative delta

    def test_empty_strikes_raises(self, selector):
        with pytest.raises(ValueError, match="No strikes"):
            selector.select_strike(100, [], [], target_delta=0.3)


class TestSpreadStrikes:

    def test_spread_returns_two_legs(self, selector, chain):
        result = selector.select_spread_strikes(
            spot=chain["spot"], strikes=chain["strikes"],
            ivs=chain["ivs"], oi=chain["oi"],
        )
        assert "long" in result
        assert "short" in result
        assert result["long"].strike != result["short"].strike

    def test_call_spread_ordering(self, selector, chain):
        """Long leg should be closer to ATM (higher delta) than short leg."""
        result = selector.select_spread_strikes(
            spot=chain["spot"], strikes=chain["strikes"],
            ivs=chain["ivs"], oi=chain["oi"],
            is_call=True,
        )
        # For calls, higher delta = closer to ATM = lower strike typically
        assert abs(result["long"].estimated_delta) >= abs(result["short"].estimated_delta) - 0.1


class TestDelta:

    def test_atm_call_near_050(self, selector):
        d = selector._estimate_delta(100, 100, 0.20, 30/365, True)
        assert 0.4 < d < 0.6

    def test_deep_itm_call_near_1(self, selector):
        d = selector._estimate_delta(100, 80, 0.20, 30/365, True)
        assert d > 0.8

    def test_deep_otm_put_near_neg1(self, selector):
        d = selector._estimate_delta(100, 120, 0.20, 30/365, False)
        assert d < -0.5
