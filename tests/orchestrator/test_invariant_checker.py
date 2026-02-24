"""Unit tests for Five Invariant Checker."""
import pytest
from agents.orchestrator.invariant_checker import InvariantChecker


@pytest.fixture
def checker():
    return InvariantChecker(
        max_net_delta=500,
        max_vega_pct=2.0,
        max_margin_util=0.80,
        max_concentration_pct=40.0,
        max_daily_drawdown_pct=3.0,
    )


@pytest.fixture
def clean_snapshot():
    return {
        "net_delta": 100,
        "net_vega": 0.5,
        "margin_utilization": 0.30,
        "concentration": {"NIFTY": 35.0},
        "daily_pnl": -1.0,
    }


class TestClean:
    def test_clean_passes(self, checker, clean_snapshot):
        result = checker.check(clean_snapshot)
        assert result.passed is True
        assert len(result.violations) == 0


class TestDelta:
    def test_delta_violation(self, checker, clean_snapshot):
        clean_snapshot["net_delta"] = 600
        result = checker.check(clean_snapshot)
        assert not result.passed
        assert any(v.invariant == "net_delta" for v in result.violations)


class TestVega:
    def test_vega_violation(self, checker, clean_snapshot):
        clean_snapshot["net_vega"] = 3.0
        result = checker.check(clean_snapshot)
        assert any(v.invariant == "net_vega" for v in result.violations)


class TestMargin:
    def test_margin_violation(self, checker, clean_snapshot):
        clean_snapshot["margin_utilization"] = 0.90
        result = checker.check(clean_snapshot)
        assert any(v.invariant == "margin_utilization" for v in result.violations)


class TestConcentration:
    def test_concentration_violation(self, checker, clean_snapshot):
        clean_snapshot["concentration"] = {"NIFTY": 50.0}
        result = checker.check(clean_snapshot)
        assert any(v.invariant == "concentration" for v in result.violations)


class TestDrawdown:
    def test_drawdown_violation(self, checker, clean_snapshot):
        clean_snapshot["daily_pnl"] = -5.0
        result = checker.check(clean_snapshot)
        assert any(v.invariant == "daily_drawdown" for v in result.violations)


class TestMultiple:
    def test_multiple_violations(self, checker):
        snap = {
            "net_delta": 700,
            "net_vega": 5.0,
            "margin_utilization": 0.95,
            "concentration": {"NIFTY": 60.0},
            "daily_pnl": -4.0,
        }
        result = checker.check(snap)
        assert not result.passed
        assert len(result.violations) == 5  # all five violated
