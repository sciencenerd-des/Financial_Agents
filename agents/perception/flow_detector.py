"""
Institutional Flow Detector.

Analyses option chain Open Interest (OI) data to detect institutional
positioning, calculate max pain, decompose Put-Call Ratios, and generate
actionable flow signals for downstream agents.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class PCRDecomposition:
    """Decomposed Put-Call Ratio with ITM/OTM segmentation."""
    overall_pcr: float = 1.0
    itm_pcr: float = 1.0
    otm_pcr: float = 1.0
    total_call_oi: float = 0.0
    total_put_oi: float = 0.0
    interpretation: str = "neutral"  # "bullish_hedging", "bearish_positioning", "neutral"


@dataclass
class OIChange:
    """Significant OI change at a particular strike."""
    strike: float
    side: str  # "call" or "put"
    oi_change: float
    oi_change_pct: float
    signal: str  # "build_up", "unwinding", "short_covering", "fresh_short"


@dataclass
class FlowSignal:
    """Aggregated institutional flow signal."""
    max_pain: float
    max_pain_distance_pct: float  # distance from spot to max pain as %
    pcr: PCRDecomposition
    significant_oi_changes: list[OIChange]
    bias: str  # "bullish", "bearish", "neutral"
    strength: float  # 0.0 to 1.0
    summary: str


# ---------------------------------------------------------------------------
# Flow Detector
# ---------------------------------------------------------------------------

class FlowDetector:
    """
    Analyses option chain OI data to detect institutional positioning.
    """

    def __init__(self, oi_change_threshold: float = 0.20):
        """
        Parameters
        ----------
        oi_change_threshold : float
            Minimum percentage change in OI to flag as significant (default 20%).
        """
        self._oi_change_threshold = oi_change_threshold

    # ---- Max Pain ----------------------------------------------------------

    @staticmethod
    def calculate_max_pain(
        strikes: list[float],
        call_oi: list[float],
        put_oi: list[float],
    ) -> float:
        """
        Calculate max pain — the strike where total option-buyer losses
        are maximised (equivalently, where option writers pay the least).

        For each candidate settlement price S:
          loss = Σ call_oi[i] * max(S - K[i], 0) + Σ put_oi[i] * max(K[i] - S, 0)

        Max pain = strike S that minimises total loss for option writers
        (= maximises pain for option buyers).
        """
        if not strikes:
            return 0.0

        strikes_arr = np.array(strikes, dtype=float)
        call_oi_arr = np.array(call_oi, dtype=float)
        put_oi_arr = np.array(put_oi, dtype=float)

        min_loss = float("inf")
        max_pain_strike = strikes_arr[0]

        for s in strikes_arr:
            call_loss = np.sum(call_oi_arr * np.maximum(s - strikes_arr, 0))
            put_loss = np.sum(put_oi_arr * np.maximum(strikes_arr - s, 0))
            total = call_loss + put_loss
            if total < min_loss:
                min_loss = total
                max_pain_strike = s

        return float(max_pain_strike)

    # ---- PCR Decomposition -------------------------------------------------

    @staticmethod
    def decompose_pcr(
        strikes: list[float],
        call_oi: list[float],
        put_oi: list[float],
        spot: float,
    ) -> PCRDecomposition:
        """
        Decompose Put-Call Ratio into overall, ITM, and OTM components.

        ITM calls = K < spot, OTM calls = K > spot
        ITM puts  = K > spot, OTM puts  = K < spot
        """
        if not strikes:
            return PCRDecomposition()

        strikes_arr = np.array(strikes, dtype=float)
        call_arr = np.array(call_oi, dtype=float)
        put_arr = np.array(put_oi, dtype=float)

        total_call = float(np.sum(call_arr))
        total_put = float(np.sum(put_arr))
        overall = total_put / total_call if total_call > 0 else 1.0

        # ITM/OTM split
        itm_call_mask = strikes_arr < spot
        otm_call_mask = strikes_arr >= spot
        itm_put_mask = strikes_arr > spot
        otm_put_mask = strikes_arr <= spot

        itm_call_oi = float(np.sum(call_arr[itm_call_mask]))
        otm_call_oi = float(np.sum(call_arr[otm_call_mask]))
        itm_put_oi = float(np.sum(put_arr[itm_put_mask]))
        otm_put_oi = float(np.sum(put_arr[otm_put_mask]))

        itm_pcr = itm_put_oi / itm_call_oi if itm_call_oi > 0 else 1.0
        otm_pcr = otm_put_oi / otm_call_oi if otm_call_oi > 0 else 1.0

        # Interpretation heuristic
        if otm_pcr > 1.3:
            interpretation = "bearish_positioning"
        elif otm_pcr < 0.7:
            interpretation = "bullish_positioning"
        elif itm_pcr > 1.5 and otm_pcr < 1.0:
            interpretation = "bullish_hedging"
        else:
            interpretation = "neutral"

        return PCRDecomposition(
            overall_pcr=round(overall, 3),
            itm_pcr=round(itm_pcr, 3),
            otm_pcr=round(otm_pcr, 3),
            total_call_oi=total_call,
            total_put_oi=total_put,
            interpretation=interpretation,
        )

    # ---- OI Change Analysis ------------------------------------------------

    def analyze_oi_changes(
        self,
        strikes: list[float],
        current_call_oi: list[float],
        current_put_oi: list[float],
        previous_call_oi: list[float] | None = None,
        previous_put_oi: list[float] | None = None,
    ) -> list[OIChange]:
        """
        Detect significant OI changes across strikes.
        Returns only changes exceeding `self._oi_change_threshold`.
        """
        if previous_call_oi is None or previous_put_oi is None:
            return []

        changes: list[OIChange] = []

        for i, k in enumerate(strikes):
            # Call OI change
            prev_c = previous_call_oi[i] if i < len(previous_call_oi) else 0
            curr_c = current_call_oi[i] if i < len(current_call_oi) else 0
            if prev_c > 0:
                c_pct = (curr_c - prev_c) / prev_c
                if abs(c_pct) >= self._oi_change_threshold:
                    changes.append(OIChange(
                        strike=k, side="call",
                        oi_change=curr_c - prev_c,
                        oi_change_pct=round(c_pct, 3),
                        signal="build_up" if c_pct > 0 else "unwinding",
                    ))

            # Put OI change
            prev_p = previous_put_oi[i] if i < len(previous_put_oi) else 0
            curr_p = current_put_oi[i] if i < len(current_put_oi) else 0
            if prev_p > 0:
                p_pct = (curr_p - prev_p) / prev_p
                if abs(p_pct) >= self._oi_change_threshold:
                    changes.append(OIChange(
                        strike=k, side="put",
                        oi_change=curr_p - prev_p,
                        oi_change_pct=round(p_pct, 3),
                        signal="build_up" if p_pct > 0 else "short_covering",
                    ))

        if changes:
            logger.info("Detected %d significant OI changes (threshold=%.0f%%)", len(changes), self._oi_change_threshold * 100)
        return changes

    # ---- Combined Flow Signal ----------------------------------------------

    def detect_flow_signals(
        self,
        spot: float,
        strikes: list[float],
        call_oi: list[float],
        put_oi: list[float],
        previous_call_oi: list[float] | None = None,
        previous_put_oi: list[float] | None = None,
    ) -> FlowSignal:
        """Combine max pain, PCR, and OI changes into a single FlowSignal."""
        max_pain = self.calculate_max_pain(strikes, call_oi, put_oi)
        pcr = self.decompose_pcr(strikes, call_oi, put_oi, spot)
        oi_changes = self.analyze_oi_changes(
            strikes, call_oi, put_oi, previous_call_oi, previous_put_oi
        )

        # Distance from spot to max pain
        mp_dist = (max_pain - spot) / spot * 100 if spot > 0 else 0.0

        # Bias heuristic: combine PCR interpretation and max pain direction
        bullish_score = 0.0
        bearish_score = 0.0

        if pcr.interpretation == "bullish_positioning":
            bullish_score += 0.4
        elif pcr.interpretation == "bearish_positioning":
            bearish_score += 0.4
        elif pcr.interpretation == "bullish_hedging":
            bullish_score += 0.2

        if mp_dist > 0.5:
            bullish_score += 0.3  # max pain above spot → gravitational pull up
        elif mp_dist < -0.5:
            bearish_score += 0.3

        # OI build-up signals
        for ch in oi_changes:
            if ch.side == "put" and ch.signal == "build_up":
                bearish_score += 0.1
            elif ch.side == "call" and ch.signal == "build_up":
                bullish_score += 0.1

        total = bullish_score + bearish_score
        strength = min(1.0, total)

        if bullish_score > bearish_score + 0.15:
            bias = "bullish"
        elif bearish_score > bullish_score + 0.15:
            bias = "bearish"
        else:
            bias = "neutral"

        summary = (
            f"MaxPain={max_pain:.0f} ({mp_dist:+.1f}% from spot) | "
            f"PCR={pcr.overall_pcr:.2f} ({pcr.interpretation}) | "
            f"OI changes={len(oi_changes)} | Bias={bias}"
        )

        return FlowSignal(
            max_pain=max_pain,
            max_pain_distance_pct=round(mp_dist, 2),
            pcr=pcr,
            significant_oi_changes=oi_changes,
            bias=bias,
            strength=round(strength, 2),
            summary=summary,
        )

    # ---- Payload helper ----------------------------------------------------

    def to_payload(self, symbol: str, flow: FlowSignal) -> dict[str, Any]:
        """Build the `market.flow` event payload."""
        return {
            "symbol": symbol,
            "max_pain": flow.max_pain,
            "max_pain_distance_pct": flow.max_pain_distance_pct,
            "pcr_overall": flow.pcr.overall_pcr,
            "pcr_itm": flow.pcr.itm_pcr,
            "pcr_otm": flow.pcr.otm_pcr,
            "pcr_interpretation": flow.pcr.interpretation,
            "significant_oi_changes": [
                {
                    "strike": c.strike,
                    "side": c.side,
                    "oi_change": c.oi_change,
                    "oi_change_pct": c.oi_change_pct,
                    "signal": c.signal,
                }
                for c in flow.significant_oi_changes
            ],
            "bias": flow.bias,
            "strength": flow.strength,
            "summary": flow.summary,
        }
