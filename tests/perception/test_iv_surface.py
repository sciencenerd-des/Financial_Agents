"""Unit tests for the SABR IV Surface Engine."""
import math
import pytest
import numpy as np

from agents.perception.iv_surface import (
    IVSurfaceEngine,
    SABRParams,
    sabr_implied_vol,
)


# ---------------------------------------------------------------------------
# 1. Hagan approximation sanity checks
# ---------------------------------------------------------------------------

class TestSABRHagan:
    """Tests for the raw sabr_implied_vol function."""

    def test_atm_vol_positive(self):
        """ATM vol should be positive and reasonable."""
        vol = sabr_implied_vol(
            forward=100, strike=100, time_to_expiry=0.25,
            alpha=0.3, beta=0.5, rho=-0.2, nu=0.4,
        )
        assert vol > 0
        assert vol < 2.0  # sanity upper bound

    def test_symmetry_at_atm(self):
        """Slightly above and below ATM should be close but not identical (skew)."""
        vol_up = sabr_implied_vol(100, 101, 0.25, 0.3, 0.5, -0.2, 0.4)
        vol_dn = sabr_implied_vol(100, 99, 0.25, 0.3, 0.5, -0.2, 0.4)
        # With negative rho, put wing should be slightly higher
        assert vol_dn > vol_up

    def test_zero_nu_gives_flat_smile(self):
        """When vol-of-vol is zero the smile should be nearly flat."""
        vols = [
            sabr_implied_vol(100, k, 0.5, 0.25, 0.5, 0.0, 0.001)
            for k in [90, 95, 100, 105, 110]
        ]
        # Spread should be tiny
        assert max(vols) - min(vols) < 0.02

    def test_zero_expiry_fallback(self):
        """Zero expiry should return alpha as fallback."""
        vol = sabr_implied_vol(100, 100, 0.0, 0.3, 0.5, -0.2, 0.4)
        assert vol == pytest.approx(0.3)


# ---------------------------------------------------------------------------
# 2. IVSurfaceEngine calibration
# ---------------------------------------------------------------------------

@pytest.fixture
def synthetic_smile():
    """Generate a smile from known SABR params, then calibrate back."""
    F = 22000.0  # NIFTY-like forward
    T = 30 / 365.0  # 30 days
    true_alpha = 0.8
    true_rho = -0.25
    true_nu = 0.4
    beta = 0.5

    strikes = [F * (1 + d) for d in np.linspace(-0.08, 0.08, 17)]
    market_ivs = [
        sabr_implied_vol(F, k, T, true_alpha, beta, true_rho, true_nu)
        for k in strikes
    ]
    return {
        "forward": F,
        "strikes": strikes,
        "market_ivs": market_ivs,
        "time_to_expiry": T,
        "true": SABRParams(alpha=true_alpha, beta=beta, rho=true_rho, nu=true_nu),
    }


class TestIVSurfaceCalibration:

    def test_calibration_recovers_params(self, synthetic_smile):
        """Calibrating against a synthetic smile should recover the true params."""
        engine = IVSurfaceEngine(beta=0.5)
        params = engine.calibrate(
            forward=synthetic_smile["forward"],
            strikes=synthetic_smile["strikes"],
            market_ivs=synthetic_smile["market_ivs"],
            time_to_expiry=synthetic_smile["time_to_expiry"],
        )

        assert params.alpha == pytest.approx(synthetic_smile["true"].alpha, abs=0.05)
        assert params.rho == pytest.approx(synthetic_smile["true"].rho, abs=0.05)
        assert params.nu == pytest.approx(synthetic_smile["true"].nu, abs=0.1)
        assert params.calibration_error < 1e-6

    def test_get_iv_after_calibration(self, synthetic_smile):
        """get_iv should return values close to the synthetic market IVs."""
        engine = IVSurfaceEngine(beta=0.5)
        engine.calibrate(
            forward=synthetic_smile["forward"],
            strikes=synthetic_smile["strikes"],
            market_ivs=synthetic_smile["market_ivs"],
            time_to_expiry=synthetic_smile["time_to_expiry"],
        )

        for k, mkt in zip(synthetic_smile["strikes"], synthetic_smile["market_ivs"]):
            assert engine.get_iv(k) == pytest.approx(mkt, abs=0.001)

    def test_too_few_strikes_uses_defaults(self):
        """Fewer than 3 strikes should fall back to default params."""
        engine = IVSurfaceEngine()
        params = engine.calibrate(
            forward=100, strikes=[100], market_ivs=[0.2], time_to_expiry=0.25
        )
        assert params.calibration_error == float("inf")

    def test_get_iv_without_calibration_raises(self):
        """Calling get_iv before calibrating should raise."""
        engine = IVSurfaceEngine()
        with pytest.raises(RuntimeError, match="Must calibrate"):
            engine.get_iv(100)


# ---------------------------------------------------------------------------
# 3. Anomaly detection
# ---------------------------------------------------------------------------

class TestAnomalyDetection:

    def test_no_anomalies_on_perfect_fit(self, synthetic_smile):
        """A perfect fit should produce zero anomalies."""
        engine = IVSurfaceEngine(beta=0.5)
        engine.calibrate(
            forward=synthetic_smile["forward"],
            strikes=synthetic_smile["strikes"],
            market_ivs=synthetic_smile["market_ivs"],
            time_to_expiry=synthetic_smile["time_to_expiry"],
        )
        anomalies = engine.detect_anomalies(
            synthetic_smile["strikes"], synthetic_smile["market_ivs"]
        )
        assert len(anomalies) == 0

    def test_detects_outlier(self, synthetic_smile):
        """An intentionally spiked IV should be flagged."""
        engine = IVSurfaceEngine(beta=0.5, anomaly_threshold=2.0)
        engine.calibrate(
            forward=synthetic_smile["forward"],
            strikes=synthetic_smile["strikes"],
            market_ivs=synthetic_smile["market_ivs"],
            time_to_expiry=synthetic_smile["time_to_expiry"],
        )

        # Spike one IV way above the fitted curve
        tampered_ivs = list(synthetic_smile["market_ivs"])
        tampered_ivs[5] += 0.15  # add 15 vol points

        anomalies = engine.detect_anomalies(synthetic_smile["strikes"], tampered_ivs)
        assert len(anomalies) >= 1
        assert any(a.direction == "rich" for a in anomalies)


# ---------------------------------------------------------------------------
# 4. Skew metrics
# ---------------------------------------------------------------------------

class TestSkewMetrics:

    def test_skew_keys(self, synthetic_smile):
        engine = IVSurfaceEngine(beta=0.5)
        engine.calibrate(
            forward=synthetic_smile["forward"],
            strikes=synthetic_smile["strikes"],
            market_ivs=synthetic_smile["market_ivs"],
            time_to_expiry=synthetic_smile["time_to_expiry"],
        )
        skew = engine.skew_metrics(synthetic_smile["strikes"])
        assert "put_skew_25d" in skew
        assert "rr_25d" in skew
        assert "butterfly_25d" in skew
        assert "atm_iv" in skew
        assert skew["atm_iv"] > 0

    def test_negative_rho_gives_put_skew(self, synthetic_smile):
        """With negative rho, put skew should be positive (put wing higher)."""
        engine = IVSurfaceEngine(beta=0.5)
        engine.calibrate(
            forward=synthetic_smile["forward"],
            strikes=synthetic_smile["strikes"],
            market_ivs=synthetic_smile["market_ivs"],
            time_to_expiry=synthetic_smile["time_to_expiry"],
        )
        skew = engine.skew_metrics(synthetic_smile["strikes"])
        assert skew["put_skew_25d"] > 0  # put wing > ATM


# ---------------------------------------------------------------------------
# 5. Payload helper
# ---------------------------------------------------------------------------

class TestPayload:

    def test_to_payload_structure(self, synthetic_smile):
        engine = IVSurfaceEngine(beta=0.5)
        engine.calibrate(
            forward=synthetic_smile["forward"],
            strikes=synthetic_smile["strikes"],
            market_ivs=synthetic_smile["market_ivs"],
            time_to_expiry=synthetic_smile["time_to_expiry"],
        )
        payload = engine.to_payload("NIFTY", synthetic_smile["strikes"], synthetic_smile["market_ivs"])
        assert payload["symbol"] == "NIFTY"
        assert "sabr_alpha" in payload
        assert "sabr_rho" in payload
        assert "sabr_nu" in payload
        assert "skew" in payload
        assert "anomalies" in payload
        assert isinstance(payload["anomalies"], list)
