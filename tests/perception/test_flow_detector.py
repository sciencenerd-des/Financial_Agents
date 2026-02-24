"""Unit tests for the Institutional Flow Detector."""
import pytest
import numpy as np

from agents.perception.flow_detector import FlowDetector, PCRDecomposition


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def detector():
    return FlowDetector(oi_change_threshold=0.20)


@pytest.fixture
def sample_chain():
    """A simple 5-strike option chain around spot=22000."""
    return {
        "spot": 22000.0,
        "strikes": [21800, 21900, 22000, 22100, 22200],
        "call_oi": [5000, 8000, 15000, 20000, 25000],
        "put_oi":  [25000, 20000, 15000, 8000, 5000],
    }


# ---------------------------------------------------------------------------
# Max Pain
# ---------------------------------------------------------------------------

class TestMaxPain:

    def test_max_pain_basic(self, sample_chain):
        """Max pain should be around the middle strikes where pain is maximised."""
        mp = FlowDetector.calculate_max_pain(
            sample_chain["strikes"],
            sample_chain["call_oi"],
            sample_chain["put_oi"],
        )
        # Max pain should be one of the strikes
        assert mp in sample_chain["strikes"]

    def test_max_pain_hand_computed(self):
        """Hand-computed example: symmetric OI at 3 strikes."""
        strikes = [100, 110, 120]
        call_oi = [0, 0, 100]  # All call OI at 120
        put_oi = [100, 0, 0]   # All put OI at 100

        # At S=100: call_loss=0, put_loss=0 → total=0
        # At S=110: call_loss=0, put_loss=100*(100-110)<0→0 → actually max(100-110,0)=0
        #   ...wait: put_loss = put_oi[i] * max(K[i]-S, 0)
        #   S=110: put at K=100 → max(100-110,0)=0, call at K=120 → max(110-120,0)=0 → total=0
        # At S=120: call at 120 → max(120-120,0)=0, put at 100 →max(100-120,0)=0 → total=0
        # Hmm, all zero. Use a different example.

        strikes2 = [100, 110, 120]
        call_oi2 = [100, 50, 10]
        put_oi2 = [10, 50, 100]

        # At S=100: call_loss = 100*0 + 50*0 + 10*0 = 0
        #           put_loss  = 10*0 + 50*10 + 100*20 = 2500
        #           total = 2500
        # At S=110: call_loss = 100*10 + 50*0 + 10*0 = 1000
        #           put_loss  = 10*0 + 50*0 + 100*10 = 1000
        #           total = 2000
        # At S=120: call_loss = 100*20 + 50*10 + 10*0 = 2500
        #           put_loss  = 10*0 + 50*0 + 100*0 = 0
        #           total = 2500
        # Minimum at S=110 → max pain = 110
        mp = FlowDetector.calculate_max_pain(strikes2, call_oi2, put_oi2)
        assert mp == 110

    def test_max_pain_empty(self):
        assert FlowDetector.calculate_max_pain([], [], []) == 0.0


# ---------------------------------------------------------------------------
# PCR Decomposition
# ---------------------------------------------------------------------------

class TestPCRDecomposition:

    def test_overall_pcr(self, sample_chain):
        pcr = FlowDetector.decompose_pcr(
            sample_chain["strikes"],
            sample_chain["call_oi"],
            sample_chain["put_oi"],
            sample_chain["spot"],
        )
        expected = sum(sample_chain["put_oi"]) / sum(sample_chain["call_oi"])
        assert pcr.overall_pcr == pytest.approx(expected, abs=0.01)

    def test_itm_otm_split(self):
        """With spot=100, K=90 is ITM call / OTM put, K=110 is OTM call / ITM put."""
        strikes = [90, 100, 110]
        call_oi = [100, 50, 200]
        put_oi = [50, 50, 300]
        spot = 100

        pcr = FlowDetector.decompose_pcr(strikes, call_oi, put_oi, spot)

        # ITM calls: K<100 → strike 90, call_oi=100
        # OTM calls: K>=100 → strikes 100,110, call_oi=50+200=250
        # ITM puts: K>100 → strike 110, put_oi=300
        # OTM puts: K<=100 → strikes 90,100, put_oi=50+50=100

        assert pcr.itm_pcr == pytest.approx(300 / 100, abs=0.01)  # 3.0
        assert pcr.otm_pcr == pytest.approx(100 / 250, abs=0.01)  # 0.4

    def test_bearish_interpretation(self):
        """OTM PCR > 1.3 → bearish."""
        strikes = [90, 100, 110]
        call_oi = [10, 10, 10]
        put_oi = [10, 50, 10]
        pcr = FlowDetector.decompose_pcr(strikes, call_oi, put_oi, 100)
        # OTM puts (K<=100) = 10+50=60, OTM calls (K>=100) = 10+10=20 → OTM PCR = 3.0
        assert pcr.interpretation == "bearish_positioning"

    def test_empty_chain(self):
        pcr = FlowDetector.decompose_pcr([], [], [], 100)
        assert pcr.overall_pcr == 1.0


# ---------------------------------------------------------------------------
# OI Change Analysis
# ---------------------------------------------------------------------------

class TestOIChanges:

    def test_detects_buildup(self, detector):
        strikes = [100, 110]
        prev_call = [1000, 1000]
        curr_call = [1000, 1500]  # +50% at 110
        prev_put = [1000, 1000]
        curr_put = [1000, 1000]

        changes = detector.analyze_oi_changes(
            strikes, curr_call, curr_put, prev_call, prev_put
        )
        assert len(changes) == 1
        assert changes[0].strike == 110
        assert changes[0].side == "call"
        assert changes[0].signal == "build_up"

    def test_no_changes_below_threshold(self, detector):
        strikes = [100]
        prev = [1000]
        curr = [1100]  # +10%, below 20% threshold
        changes = detector.analyze_oi_changes(strikes, curr, [1000], prev, [1000])
        assert len(changes) == 0

    def test_no_previous_data(self, detector):
        changes = detector.analyze_oi_changes([100], [1000], [1000])
        assert len(changes) == 0


# ---------------------------------------------------------------------------
# Combined Flow Signal
# ---------------------------------------------------------------------------

class TestFlowSignal:

    def test_flow_signal_structure(self, detector, sample_chain):
        signal = detector.detect_flow_signals(
            spot=sample_chain["spot"],
            strikes=sample_chain["strikes"],
            call_oi=sample_chain["call_oi"],
            put_oi=sample_chain["put_oi"],
        )
        assert signal.max_pain > 0
        assert signal.bias in ("bullish", "bearish", "neutral")
        assert 0 <= signal.strength <= 1.0
        assert isinstance(signal.summary, str)

    def test_payload_keys(self, detector, sample_chain):
        signal = detector.detect_flow_signals(
            spot=sample_chain["spot"],
            strikes=sample_chain["strikes"],
            call_oi=sample_chain["call_oi"],
            put_oi=sample_chain["put_oi"],
        )
        payload = detector.to_payload("NIFTY", signal)
        assert payload["symbol"] == "NIFTY"
        assert "max_pain" in payload
        assert "pcr_overall" in payload
        assert "pcr_itm" in payload
        assert "pcr_otm" in payload
        assert "bias" in payload
        assert "strength" in payload
        assert "significant_oi_changes" in payload
        assert isinstance(payload["significant_oi_changes"], list)
