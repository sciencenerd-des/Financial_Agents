"""
SABR Implied Volatility Surface Engine.

Calibrates the SABR stochastic volatility model to market option chain data
and provides interpolated IV values, skew metrics, and anomaly detection.

Reference: Hagan et al. (2002), "Managing Smile Risk"
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.optimize import minimize

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# SABR Hagan (2002) closed-form approximation
# ---------------------------------------------------------------------------

def sabr_implied_vol(
    forward: float,
    strike: float,
    time_to_expiry: float,
    alpha: float,
    beta: float,
    rho: float,
    nu: float,
) -> float:
    """
    Compute the SABR implied volatility using the Hagan (2002) approximation.

    Parameters
    ----------
    forward : float  – Forward price of the underlying.
    strike  : float  – Option strike.
    time_to_expiry : float – Time to expiry in years.
    alpha   : float  – Initial volatility level (> 0).
    beta    : float  – CEV exponent, typically fixed (0 ≤ β ≤ 1).
    rho     : float  – Correlation between asset and vol Brownian motions (-1 < ρ < 1).
    nu      : float  – Vol-of-vol (≥ 0).

    Returns
    -------
    float – Implied Black volatility.
    """
    if time_to_expiry <= 0:
        return alpha  # fallback

    eps = 1e-10
    F, K, T = forward, strike, time_to_expiry

    # ATM special case
    if abs(F - K) < eps:
        Fmid = F
        fmid_pow = Fmid ** (1.0 - beta)
        vol = (alpha / fmid_pow) * (
            1.0
            + (
                ((1.0 - beta) ** 2 / 24.0) * alpha**2 / fmid_pow**2
                + 0.25 * rho * beta * nu * alpha / fmid_pow
                + (2.0 - 3.0 * rho**2) / 24.0 * nu**2
            )
            * T
        )
        return max(vol, eps)

    # General (non-ATM) case
    FK = F * K
    FK_beta = FK ** ((1.0 - beta) / 2.0)
    log_FK = math.log(F / K)

    # z and x(z)
    z = (nu / alpha) * FK_beta * log_FK
    # Avoid division by zero in x(z)
    sqrt_term = math.sqrt(1.0 - 2.0 * rho * z + z**2)
    x_z = math.log((sqrt_term + z - rho) / (1.0 - rho + eps) + eps)

    if abs(x_z) < eps:
        x_z = 1.0

    # Leading term
    A = alpha / (FK_beta * (1.0 + (1.0 - beta) ** 2 / 24.0 * log_FK**2 + (1.0 - beta) ** 4 / 1920.0 * log_FK**4))

    # Correction term
    B = 1.0 + (
        ((1.0 - beta) ** 2 / 24.0) * alpha**2 / FK_beta**2
        + 0.25 * rho * beta * nu * alpha / FK_beta
        + (2.0 - 3.0 * rho**2) / 24.0 * nu**2
    ) * T

    vol = A * (z / x_z) * B
    return max(vol, eps)


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class SABRParams:
    """Calibrated SABR parameters for a single expiry slice."""
    alpha: float = 0.2
    beta: float = 0.5   # fixed by convention for equity indices
    rho: float = -0.2
    nu: float = 0.3
    forward: float = 0.0
    time_to_expiry: float = 0.0
    calibration_error: float = float("inf")


@dataclass
class IVAnomaly:
    """An anomaly detected in the IV surface."""
    strike: float
    market_iv: float
    model_iv: float
    z_score: float
    direction: str  # "rich" or "cheap"


# ---------------------------------------------------------------------------
# IV Surface Engine
# ---------------------------------------------------------------------------

class IVSurfaceEngine:
    """
    Calibrates a SABR model to a set of option chain strikes and
    provides interpolation, skew metrics, and anomaly detection.
    """

    def __init__(self, beta: float = 0.5, anomaly_threshold: float = 2.0):
        """
        Parameters
        ----------
        beta : float – Fixed CEV exponent (default 0.5 for equity indices).
        anomaly_threshold : float – Z-score threshold for anomaly flagging.
        """
        self._beta = beta
        self._anomaly_threshold = anomaly_threshold
        self._params: SABRParams | None = None

    @property
    def params(self) -> SABRParams | None:
        return self._params

    # ---- calibration -------------------------------------------------------

    def calibrate(
        self,
        forward: float,
        strikes: list[float],
        market_ivs: list[float],
        time_to_expiry: float,
    ) -> SABRParams:
        """
        Calibrate SABR (alpha, rho, nu) to a slice of market IVs.

        Parameters
        ----------
        forward        – Forward price.
        strikes        – List of option strikes.
        market_ivs     – Corresponding market implied vols.
        time_to_expiry – Time to expiry in years.

        Returns
        -------
        SABRParams with calibrated values.
        """
        if len(strikes) < 3:
            logger.warning("Too few strikes for calibration (%d), using defaults", len(strikes))
            self._params = SABRParams(forward=forward, time_to_expiry=time_to_expiry)
            return self._params

        strikes_arr = np.array(strikes, dtype=float)
        ivs_arr = np.array(market_ivs, dtype=float)

        beta = self._beta

        def objective(x: np.ndarray) -> float:
            a, r, v = x
            if a <= 0 or v < 0 or abs(r) >= 1:
                return 1e6
            model_ivs = np.array([
                sabr_implied_vol(forward, k, time_to_expiry, a, beta, r, v)
                for k in strikes_arr
            ])
            return float(np.sum((model_ivs - ivs_arr) ** 2))

        # Initial guess: alpha ~ ATM vol * F^(1-beta), rho ~ -0.2, nu ~ 0.3
        atm_idx = int(np.argmin(np.abs(strikes_arr - forward)))
        alpha0 = ivs_arr[atm_idx] * forward ** (1.0 - beta)

        result = minimize(
            objective,
            x0=[alpha0, -0.2, 0.3],
            method="Nelder-Mead",
            options={"maxiter": 2000, "xatol": 1e-8, "fatol": 1e-8},
        )

        a_opt, r_opt, v_opt = result.x
        # Clamp parameters to valid ranges
        r_opt = max(-0.999, min(0.999, r_opt))
        v_opt = max(0.001, v_opt)
        a_opt = max(0.001, a_opt)

        self._params = SABRParams(
            alpha=float(a_opt),
            beta=beta,
            rho=float(r_opt),
            nu=float(v_opt),
            forward=forward,
            time_to_expiry=time_to_expiry,
            calibration_error=float(result.fun),
        )

        logger.info(
            "SABR calibrated: α=%.4f ρ=%.4f ν=%.4f  error=%.6f",
            a_opt, r_opt, v_opt, result.fun,
        )
        return self._params

    # ---- interpolation -----------------------------------------------------

    def get_iv(self, strike: float) -> float:
        """Return the SABR-implied vol for an arbitrary strike after calibration."""
        if self._params is None:
            raise RuntimeError("Must calibrate before calling get_iv()")
        p = self._params
        return sabr_implied_vol(p.forward, strike, p.time_to_expiry, p.alpha, p.beta, p.rho, p.nu)

    # ---- anomaly detection -------------------------------------------------

    def detect_anomalies(
        self,
        strikes: list[float],
        market_ivs: list[float],
    ) -> list[IVAnomaly]:
        """
        Compare market IVs to the fitted SABR curve and flag any that deviate
        beyond `self._anomaly_threshold` standard deviations.
        """
        if self._params is None:
            raise RuntimeError("Must calibrate before detecting anomalies")

        model_ivs = np.array([self.get_iv(k) for k in strikes])
        market_arr = np.array(market_ivs)
        residuals = market_arr - model_ivs
        std = np.std(residuals) if len(residuals) > 1 else 1.0
        if std < 1e-10:
            std = 1.0

        anomalies: list[IVAnomaly] = []
        for i, (k, mkt, mdl) in enumerate(zip(strikes, market_ivs, model_ivs)):
            z = residuals[i] / std
            if abs(z) >= self._anomaly_threshold:
                anomalies.append(IVAnomaly(
                    strike=k,
                    market_iv=mkt,
                    model_iv=float(mdl),
                    z_score=float(z),
                    direction="rich" if z > 0 else "cheap",
                ))

        if anomalies:
            logger.info("Detected %d IV anomalies (threshold=%.1f σ)", len(anomalies), self._anomaly_threshold)
        return anomalies

    # ---- skew metrics ------------------------------------------------------

    def skew_metrics(self, strikes: list[float]) -> dict[str, float]:
        """
        Compute common skew metrics from the calibrated surface.

        Returns dict with:
          - put_skew_25d : approximate 25-delta put/ATM skew
          - rr_25d       : 25-delta risk reversal (call IV - put IV)
          - butterfly_25d: butterfly spread
        """
        if self._params is None:
            return {}

        F = self._params.forward
        if F <= 0 or not strikes:
            return {}

        # Approximate 25-delta strikes as ±5% from ATM for simplicity
        k_atm = F
        k_put = F * 0.95
        k_call = F * 1.05

        iv_atm = self.get_iv(k_atm)
        iv_put = self.get_iv(k_put)
        iv_call = self.get_iv(k_call)

        return {
            "put_skew_25d": iv_put - iv_atm,
            "rr_25d": iv_call - iv_put,
            "butterfly_25d": 0.5 * (iv_call + iv_put) - iv_atm,
            "atm_iv": iv_atm,
        }

    # ---- payload helper ----------------------------------------------------

    def to_payload(self, symbol: str, strikes: list[float], market_ivs: list[float]) -> dict[str, Any]:
        """Build the full `market.iv_surface` event payload."""
        anomalies = self.detect_anomalies(strikes, market_ivs)
        skew = self.skew_metrics(strikes)
        p = self._params or SABRParams()

        return {
            "symbol": symbol,
            "sabr_alpha": p.alpha,
            "sabr_beta": p.beta,
            "sabr_rho": p.rho,
            "sabr_nu": p.nu,
            "calibration_error": p.calibration_error,
            "skew": skew,
            "anomalies": [
                {"strike": a.strike, "market_iv": a.market_iv, "model_iv": a.model_iv,
                 "z_score": a.z_score, "direction": a.direction}
                for a in anomalies
            ],
            "anomaly_count": len(anomalies),
        }
