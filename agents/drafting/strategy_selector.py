"""
Strategy Selection Matrix.

Deterministic rules-based lookup: bias × regime × horizon → strategy.
Replaces the LLM-dependent strategy selection for consistent, explainable output.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Strategy universe
# ---------------------------------------------------------------------------

STRATEGIES = {
    "bull_call_spread":     {"bias": "bullish",  "legs": 2, "defined_risk": True},
    "bear_put_spread":      {"bias": "bearish",  "legs": 2, "defined_risk": True},
    "iron_condor":          {"bias": "neutral",  "legs": 4, "defined_risk": True},
    "iron_butterfly":       {"bias": "neutral",  "legs": 4, "defined_risk": True},
    "long_straddle":        {"bias": "neutral",  "legs": 2, "defined_risk": True},
    "long_strangle":        {"bias": "neutral",  "legs": 2, "defined_risk": True},
    "calendar_spread":      {"bias": "neutral",  "legs": 2, "defined_risk": True},
    "jade_lizard":          {"bias": "bullish",  "legs": 3, "defined_risk": False},
    "ratio_spread":         {"bias": "bearish",  "legs": 2, "defined_risk": False},
    "defined_risk_vertical":{"bias": "any",      "legs": 2, "defined_risk": True},
}

# ---------------------------------------------------------------------------
# Selection matrix
#
# Keys: (bias, regime_bucket, horizon)
# regime_bucket collapses the 6 HMM regimes into 3: "trending", "volatile", "quiet"
# ---------------------------------------------------------------------------

REGIME_BUCKET_MAP: dict[str, str] = {
    "Bull_Trending":   "trending",
    "Bear_Trending":   "trending",
    "Bull_Volatile":   "volatile",
    "Bear_Volatile":   "volatile",
    "Range_Quiet":     "quiet",
    "Transition":      "volatile",
    "Unknown":         "quiet",
}

SELECTION_MATRIX: dict[tuple[str, str, str], str] = {
    # ---- bullish ----------------------------------------------------------
    ("bullish", "trending",  "intraday"):     "bull_call_spread",
    ("bullish", "trending",  "swing"):        "bull_call_spread",
    ("bullish", "trending",  "positional"):   "bull_call_spread",
    ("bullish", "volatile",  "intraday"):     "jade_lizard",
    ("bullish", "volatile",  "swing"):        "bull_call_spread",
    ("bullish", "volatile",  "positional"):   "bull_call_spread",
    ("bullish", "quiet",     "intraday"):     "bull_call_spread",
    ("bullish", "quiet",     "swing"):        "calendar_spread",
    ("bullish", "quiet",     "positional"):   "calendar_spread",

    # ---- bearish ----------------------------------------------------------
    ("bearish", "trending",  "intraday"):     "bear_put_spread",
    ("bearish", "trending",  "swing"):        "bear_put_spread",
    ("bearish", "trending",  "positional"):   "bear_put_spread",
    ("bearish", "volatile",  "intraday"):     "bear_put_spread",
    ("bearish", "volatile",  "swing"):        "bear_put_spread",
    ("bearish", "volatile",  "positional"):   "ratio_spread",
    ("bearish", "quiet",     "intraday"):     "bear_put_spread",
    ("bearish", "quiet",     "swing"):        "bear_put_spread",
    ("bearish", "quiet",     "positional"):   "calendar_spread",

    # ---- neutral ----------------------------------------------------------
    ("neutral", "trending",  "intraday"):     "iron_condor",
    ("neutral", "trending",  "swing"):        "iron_condor",
    ("neutral", "trending",  "positional"):   "iron_condor",
    ("neutral", "volatile",  "intraday"):     "long_straddle",
    ("neutral", "volatile",  "swing"):        "long_strangle",
    ("neutral", "volatile",  "positional"):   "long_strangle",
    ("neutral", "quiet",     "intraday"):     "iron_butterfly",
    ("neutral", "quiet",     "swing"):        "iron_condor",
    ("neutral", "quiet",     "positional"):   "iron_condor",
}

FALLBACK_STRATEGY = "defined_risk_vertical"


# ---------------------------------------------------------------------------
# Data class
# ---------------------------------------------------------------------------

@dataclass
class StrategyRecommendation:
    strategy: str
    confidence_modifier: float  # additive adjustment to base confidence
    regime_bucket: str
    rationale: str


# ---------------------------------------------------------------------------
# Selector
# ---------------------------------------------------------------------------

class StrategySelector:
    """Select the optimal options strategy based on bias, regime, and horizon."""

    @staticmethod
    def bucket_regime(regime: str) -> str:
        """Map a 6-state HMM regime to a 3-bucket category."""
        return REGIME_BUCKET_MAP.get(regime, "quiet")

    def select(
        self,
        bias: str,
        regime: str,
        horizon: str,
    ) -> StrategyRecommendation:
        """
        Look up the best strategy for the given market conditions.

        Parameters
        ----------
        bias    : "bullish", "bearish", or "neutral"
        regime  : HMM regime name (e.g. "Bull_Trending")
        horizon : "intraday", "swing", or "positional"
        """
        bucket = self.bucket_regime(regime)
        key = (bias.lower(), bucket, horizon.lower())

        strategy = SELECTION_MATRIX.get(key, FALLBACK_STRATEGY)

        # Confidence modifier: trending regimes get a boost, volatile gets a penalty
        if bucket == "trending":
            conf_mod = 0.05
        elif bucket == "volatile":
            conf_mod = -0.10
        else:
            conf_mod = 0.0

        rationale = (
            f"Selected '{strategy}' for bias={bias}, regime={regime} "
            f"(bucket={bucket}), horizon={horizon}"
        )
        logger.info(rationale)

        return StrategyRecommendation(
            strategy=strategy,
            confidence_modifier=conf_mod,
            regime_bucket=bucket,
            rationale=rationale,
        )
