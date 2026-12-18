"""
Strike Selector.

Delta-based strike selection with IV skew awareness and liquidity filtering.
Picks optimal strikes for each leg of an options strategy.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class StrikeChoice:
    """A selected strike with reasoning."""
    strike: float
    iv: float
    estimated_delta: float
    oi: float
    reason: str


class StrikeSelector:
    """
    Select optimal strikes for options strategy legs.
    """

    def __init__(self, min_oi: float = 500):
        """
        Parameters
        ----------
        min_oi : float – Minimum open interest to consider a strike liquid.
        """
        self._min_oi = min_oi

    # ---- helpers -----------------------------------------------------------

    @staticmethod
    def _estimate_delta(
        spot: float, strike: float, iv: float, tte: float, is_call: bool
    ) -> float:
        """
        Quick Black-Scholes delta estimate (no dividends, r≈0 for short tenor).
        """
        if iv <= 0 or tte <= 0 or spot <= 0 or strike <= 0:
            return 0.5 if is_call else -0.5

        d1 = (math.log(spot / strike) + 0.5 * iv**2 * tte) / (iv * math.sqrt(tte))
        # Approximate Φ(d1) using the logistic function
        nd1 = 1.0 / (1.0 + math.exp(-1.7 * d1))  # logistic approx of normal CDF
        return nd1 if is_call else nd1 - 1.0

    # ---- core selection ----------------------------------------------------

    def select_strike(
        self,
        spot: float,
        strikes: list[float],
        ivs: list[float],
        oi: list[float] | None = None,
        target_delta: float = 0.30,
        is_call: bool = True,
        tte: float = 7 / 365,
        prefer: str = "cheap",  # "cheap" or "rich"
    ) -> StrikeChoice:
        """
        Pick the strike closest to `target_delta` with IV/liquidity filters.

        Parameters
        ----------
        spot          – Current underlying price.
        strikes       – Available strikes.
        ivs           – Corresponding implied vols.
        oi            – Open interest per strike (optional).
        target_delta  – Desired delta magnitude (always positive, e.g. 0.30).
        is_call       – True for call leg, False for put leg.
        tte           – Time to expiry in years.
        prefer        – "cheap" to buy undervalued IV, "rich" to sell overvalued IV.
        """
        if not strikes:
            raise ValueError("No strikes provided")

        oi_arr = oi if oi is not None else [self._min_oi + 1] * len(strikes)
        candidates: list[dict] = []

        for i, (k, vol, openint) in enumerate(zip(strikes, ivs, oi_arr)):
            if openint < self._min_oi:
                continue

            delta = self._estimate_delta(spot, k, vol, tte, is_call)
            delta_dist = abs(abs(delta) - abs(target_delta))
            candidates.append({
                "idx": i,
                "strike": k,
                "iv": vol,
                "delta": delta,
                "delta_dist": delta_dist,
                "oi": openint,
            })

        if not candidates:
            # Fallback: pick ATM if nothing passes liquidity filter
            atm_idx = int(np.argmin(np.abs(np.array(strikes) - spot)))
            return StrikeChoice(
                strike=strikes[atm_idx],
                iv=ivs[atm_idx],
                estimated_delta=self._estimate_delta(spot, strikes[atm_idx], ivs[atm_idx], tte, is_call),
                oi=float(oi_arr[atm_idx]),
                reason="ATM fallback (no liquid strikes)",
            )

        # Sort: primary by delta distance, secondary by IV (cheap or rich)
        if prefer == "cheap":
            candidates.sort(key=lambda c: (c["delta_dist"], c["iv"]))
        else:  # rich
            candidates.sort(key=lambda c: (c["delta_dist"], -c["iv"]))

        best = candidates[0]
        return StrikeChoice(
            strike=best["strike"],
            iv=best["iv"],
            estimated_delta=best["delta"],
            oi=best["oi"],
            reason=f"delta≈{best['delta']:.2f} (target {target_delta:.2f}), IV={best['iv']:.3f}, OI={best['oi']:.0f}",
        )

    # ---- multi-leg helper --------------------------------------------------

    def select_spread_strikes(
        self,
        spot: float,
        strikes: list[float],
        ivs: list[float],
        oi: list[float] | None = None,
        long_delta: float = 0.30,
        short_delta: float = 0.15,
        is_call: bool = True,
        tte: float = 7 / 365,
    ) -> dict[str, StrikeChoice]:
        """Select strikes for a vertical spread (long + short leg)."""
        long_leg = self.select_strike(
            spot, strikes, ivs, oi,
            target_delta=long_delta, is_call=is_call, tte=tte, prefer="cheap",
        )
        short_leg = self.select_strike(
            spot, strikes, ivs, oi,
            target_delta=short_delta, is_call=is_call, tte=tte, prefer="rich",
        )

        # Ensure strikes are different
        if long_leg.strike == short_leg.strike:
            # Nudge short leg one strike away
            strike_arr = sorted(strikes)
            idx = strike_arr.index(long_leg.strike)
            if is_call and idx + 1 < len(strike_arr):
                alt = strike_arr[idx + 1]
            elif not is_call and idx - 1 >= 0:
                alt = strike_arr[idx - 1]
            else:
                alt = long_leg.strike
            alt_idx = strikes.index(alt) if alt in strikes else 0
            short_leg = StrikeChoice(
                strike=alt,
                iv=ivs[alt_idx],
                estimated_delta=self._estimate_delta(spot, alt, ivs[alt_idx], tte, is_call),
                oi=float((oi or [0])[alt_idx]) if oi and alt_idx < len(oi) else 0,
                reason=f"nudged from duplicate to {alt}",
            )

        return {"long": long_leg, "short": short_leg}
