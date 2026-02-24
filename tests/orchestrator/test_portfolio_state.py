"""Unit tests for Portfolio State Manager."""
import pytest
from agents.orchestrator.portfolio_state import PortfolioStateManager


@pytest.fixture
def mgr():
    return PortfolioStateManager(capital=1_000_000)


class TestPositionTracking:

    def test_add_position(self, mgr):
        mgr.add_position("p1", "NIFTY", [
            {"action": "buy", "instrument": "call", "strike": 22000, "quantity": 50},
            {"action": "sell", "instrument": "call", "strike": 22200, "quantity": 50},
        ], spot=22000)
        assert mgr.position_count == 1

    def test_remove_position(self, mgr):
        mgr.add_position("p1", "NIFTY", [
            {"action": "buy", "instrument": "call", "strike": 22000, "quantity": 50},
        ], spot=22000)
        assert mgr.remove_position("p1") is True
        assert mgr.position_count == 0

    def test_remove_nonexistent(self, mgr):
        assert mgr.remove_position("unknown") is False


class TestSnapshot:

    def test_empty_portfolio(self, mgr):
        snap = mgr.snapshot()
        assert snap.net_delta == 0
        assert snap.position_count == 0

    def test_snapshot_aggregates_greeks(self, mgr):
        mgr.add_position("p1", "NIFTY", [
            {"action": "buy", "instrument": "call", "strike": 22000, "quantity": 50},
        ], spot=22000, iv=0.18, tte=7/365)
        snap = mgr.snapshot()
        assert snap.net_delta != 0
        assert snap.net_gamma != 0
        assert snap.position_count == 1

    def test_multiple_positions(self, mgr):
        mgr.add_position("p1", "NIFTY", [
            {"action": "buy", "instrument": "call", "strike": 22000, "quantity": 50},
        ], spot=22000)
        mgr.add_position("p2", "BANKNIFTY", [
            {"action": "buy", "instrument": "put", "strike": 52000, "quantity": 25},
        ], spot=52000)
        snap = mgr.snapshot()
        assert snap.position_count == 2
        assert "NIFTY" in snap.symbols
        assert "BANKNIFTY" in snap.symbols

    def test_concentration(self, mgr):
        mgr.add_position("p1", "NIFTY", [
            {"action": "buy", "instrument": "call", "strike": 22000, "quantity": 50},
        ], spot=22000)
        snap = mgr.snapshot()
        assert "NIFTY" in snap.concentration
        assert snap.concentration["NIFTY"] == 100.0  # only position
