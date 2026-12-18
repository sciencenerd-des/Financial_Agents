"""Unit tests for the Three-Tier Alert System."""
import pytest

from agents.perception.alert_engine import AlertEngine, AlertTier, TIER_CHANNELS


@pytest.fixture
def engine():
    return AlertEngine(tier1_threshold=0.60, tier2_anomaly_std=2.0)


# ---------------------------------------------------------------------------
# Tier 1: Regime transition alerts
# ---------------------------------------------------------------------------

class TestTier1:

    def test_regime_transition_fires_tier1(self, engine):
        alerts = engine.classify_alerts(
            regime_pred={"regime": "Bear_Volatile", "probability": 0.72, "is_transition": True}
        )
        tier1 = [a for a in alerts if a.tier == AlertTier.TIER1]
        assert len(tier1) == 1
        assert "Bear_Volatile" in tier1[0].message
        assert "push_notification" in tier1[0].channels

    def test_no_tier1_below_threshold(self, engine):
        alerts = engine.classify_alerts(
            regime_pred={"regime": "Bull_Quiet", "probability": 0.50, "is_transition": True}
        )
        tier1 = [a for a in alerts if a.tier == AlertTier.TIER1]
        assert len(tier1) == 0

    def test_no_tier1_without_transition(self, engine):
        alerts = engine.classify_alerts(
            regime_pred={"regime": "Bull_Quiet", "probability": 0.90, "is_transition": False}
        )
        tier1 = [a for a in alerts if a.tier == AlertTier.TIER1]
        assert len(tier1) == 0

    def test_tier1_channels(self, engine):
        alerts = engine.classify_alerts(
            regime_pred={"regime": "Bear_Volatile", "probability": 0.80, "is_transition": True}
        )
        assert alerts[0].channels == TIER_CHANNELS[AlertTier.TIER1]


# ---------------------------------------------------------------------------
# Tier 2: IV anomaly alerts
# ---------------------------------------------------------------------------

class TestTier2:

    def test_iv_anomaly_fires_tier2(self, engine):
        anomalies = [
            {"strike": 22500, "z_score": 3.1, "direction": "rich", "market_iv": 0.25, "model_iv": 0.20}
        ]
        alerts = engine.classify_alerts(iv_anomalies=anomalies)
        tier2 = [a for a in alerts if a.tier == AlertTier.TIER2]
        assert len(tier2) == 1
        assert "22500" in tier2[0].message
        assert "dashboard" in tier2[0].channels

    def test_no_tier2_below_threshold(self, engine):
        anomalies = [{"strike": 22000, "z_score": 1.5, "direction": "cheap"}]
        alerts = engine.classify_alerts(iv_anomalies=anomalies)
        tier2 = [a for a in alerts if a.tier == AlertTier.TIER2]
        assert len(tier2) == 0

    def test_multiple_anomalies(self, engine):
        anomalies = [
            {"strike": 22500, "z_score": 2.5, "direction": "rich"},
            {"strike": 21500, "z_score": 3.0, "direction": "cheap"},
        ]
        alerts = engine.classify_alerts(iv_anomalies=anomalies)
        tier2 = [a for a in alerts if a.tier == AlertTier.TIER2]
        assert len(tier2) == 2


# ---------------------------------------------------------------------------
# Tier 3: Flow digest
# ---------------------------------------------------------------------------

class TestTier3:

    def test_flow_signal_fires_tier3(self, engine):
        flow = {"bias": "bearish", "strength": 0.6, "max_pain": 22000, "pcr_overall": 1.15}
        alerts = engine.classify_alerts(flow_signal=flow)
        tier3 = [a for a in alerts if a.tier == AlertTier.TIER3]
        assert len(tier3) == 1
        assert "morning_digest" in tier3[0].channels

    def test_no_flow_no_tier3(self, engine):
        alerts = engine.classify_alerts()
        assert len(alerts) == 0


# ---------------------------------------------------------------------------
# Combined / routing / payload
# ---------------------------------------------------------------------------

class TestCombined:

    def test_all_tiers_at_once(self, engine):
        alerts = engine.classify_alerts(
            regime_pred={"regime": "Bear_Volatile", "probability": 0.75, "is_transition": True},
            iv_anomalies=[{"strike": 22500, "z_score": 2.8, "direction": "rich"}],
            flow_signal={"bias": "bearish", "strength": 0.5, "max_pain": 22000, "pcr_overall": 1.1},
        )
        tiers = {a.tier for a in alerts}
        assert AlertTier.TIER1 in tiers
        assert AlertTier.TIER2 in tiers
        assert AlertTier.TIER3 in tiers

    def test_route_returns_channels(self, engine):
        alerts = engine.classify_alerts(
            regime_pred={"regime": "Bear_Volatile", "probability": 0.80, "is_transition": True}
        )
        channels = AlertEngine.route(alerts[0])
        assert channels == TIER_CHANNELS[AlertTier.TIER1]

    def test_payload_structure(self, engine):
        alerts = engine.classify_alerts(
            regime_pred={"regime": "X", "probability": 0.65, "is_transition": True},
            flow_signal={"bias": "neutral", "strength": 0.0, "max_pain": 100, "pcr_overall": 1.0},
        )
        payload = AlertEngine.alerts_to_payload(alerts)
        assert payload["alert_count"] == 2
        assert payload["has_critical"] is True
        assert len(payload["alerts"]) == 2
        assert all("tier" in a for a in payload["alerts"])
