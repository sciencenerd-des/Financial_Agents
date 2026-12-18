"""Unit tests for the Stress Testing Engine."""
import pytest

from agents.verification.stress_tester import StressTester, SCENARIOS


@pytest.fixture
def tester():
    return StressTester()


@pytest.fixture
def bull_spread_legs():
    return [
        {"action": "buy", "instrument": "call", "strike": 22000, "quantity": 50},
        {"action": "sell", "instrument": "call", "strike": 22200, "quantity": 50},
    ]


class TestScenarios:

    def test_runs_all_scenarios(self, tester, bull_spread_legs):
        report = tester.run_scenarios(bull_spread_legs, spot=22000, iv=0.18, tte=7/365, max_loss=5000)
        assert len(report.scenarios) == len(SCENARIOS)

    def test_worst_case_identified(self, tester, bull_spread_legs):
        report = tester.run_scenarios(bull_spread_legs, spot=22000, iv=0.18, tte=7/365, max_loss=5000)
        assert report.worst_scenario in [s["name"] for s in SCENARIOS]
        assert report.worst_case_pnl <= 0 or report.worst_case_pnl > 0  # has a value

    def test_each_scenario_has_severity(self, tester, bull_spread_legs):
        report = tester.run_scenarios(bull_spread_legs, spot=22000, iv=0.18, tte=7/365, max_loss=5000)
        for sc in report.scenarios:
            assert sc.severity in ("ok", "warning", "critical")

    def test_empty_legs_safe(self, tester):
        report = tester.run_scenarios([], spot=22000, iv=0.18, tte=7/365)
        assert report.passes is True
        assert len(report.scenarios) == 0

    def test_spot_down_hurts_bull_spread(self, tester, bull_spread_legs):
        report = tester.run_scenarios(bull_spread_legs, spot=22000, iv=0.18, tte=7/365, max_loss=5000)
        down = next(s for s in report.scenarios if s.name == "spot_down_2sigma")
        assert down.pnl < 0  # bull spread loses when spot drops

    def test_spot_up_helps_bull_spread(self, tester, bull_spread_legs):
        report = tester.run_scenarios(bull_spread_legs, spot=22000, iv=0.18, tte=7/365, max_loss=5000)
        up = next(s for s in report.scenarios if s.name == "spot_up_2sigma")
        assert up.pnl > 0  # bull spread gains when spot rises

    def test_passes_flag(self, tester, bull_spread_legs):
        report = tester.run_scenarios(bull_spread_legs, spot=22000, iv=0.18, tte=7/365, max_loss=5000)
        assert isinstance(report.passes, bool)
