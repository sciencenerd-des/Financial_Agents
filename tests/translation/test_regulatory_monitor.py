"""Unit tests for SEBI Regulatory Monitor."""
import pytest
from agents.translation.regulatory_monitor import RegulatoryMonitor


@pytest.fixture
def monitor():
    return RegulatoryMonitor()


class TestCategoryMatching:

    def test_matches_margin_circular(self, monitor):
        circular = {"id": "C001", "title": "Revised Peak Margin Framework", "text": "All brokers must collect peak margin..."}
        result = monitor.assess_impact(circular)
        assert "margin_change" in result.categories_matched

    def test_matches_lot_size(self, monitor):
        circular = {"id": "C002", "title": "Change in Market Lot Size", "text": "Lot size for NIFTY changed to 25..."}
        result = monitor.assess_impact(circular)
        assert "lot_size_change" in result.categories_matched

    def test_no_match_for_unrelated(self, monitor):
        circular = {"id": "C003", "title": "Annual Report Guidelines", "text": "Listed companies must submit annual reports..."}
        result = monitor.assess_impact(circular)
        assert len(result.categories_matched) == 0

    def test_multiple_categories(self, monitor):
        circular = {"id": "C004", "title": "Margin and Position Limit Changes", "text": "Revised margin and position limit for client level OI..."}
        result = monitor.assess_impact(circular)
        assert len(result.categories_matched) >= 2


class TestImpactAssessment:

    def test_impact_on_positions(self, monitor):
        circular = {"id": "C005", "title": "Peak Margin Update", "text": "Peak margin norms revised..."}
        positions = {"p1": {"symbol": "NIFTY", "strategy": "iron_condor"}}
        result = monitor.assess_impact(circular, positions)
        assert len(result.impacts) >= 1
        assert result.impacts[0].affected_symbol == "NIFTY"

    def test_severity_high_for_margin(self, monitor):
        circular = {"id": "C006", "title": "Margin Framework", "text": "Peak margin requirements updated..."}
        positions = {"p1": {"symbol": "NIFTY"}}
        result = monitor.assess_impact(circular, positions)
        assert result.overall_severity in ("high", "critical")

    def test_no_positions_still_works(self, monitor):
        circular = {"id": "C007", "title": "Circuit Breaker Revision", "text": "New circuit breaker limits..."}
        result = monitor.assess_impact(circular)
        assert result.overall_severity in ("low", "medium", "high")


class TestStructure:

    def test_summary_non_empty(self, monitor):
        circular = {"id": "C008", "title": "Margin", "text": "margin norms"}
        result = monitor.assess_impact(circular)
        assert len(result.summary) > 0

    def test_required_actions_present(self, monitor):
        circular = {"id": "C009", "title": "Position Limit", "text": "client level position limit..."}
        positions = {"p1": {"symbol": "BANKNIFTY"}}
        result = monitor.assess_impact(circular, positions)
        for impact in result.impacts:
            assert len(impact.required_action) > 0
