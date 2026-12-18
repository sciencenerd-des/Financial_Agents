"""
Regime-Based Allocation Engine.

Maps the current market regime to target allocation weights (delta exposure,
vega budget, % capital deployed) so the orchestrator can size the portfolio
appropriately for the prevailing environment.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


# Regime bucket → target allocation profile
ALLOCATION_PROFILES: dict[str, dict[str, float]] = {
    "trending": {
        "max_capital_deployed_pct": 60,
        "target_net_delta_pct": 40,     # of capital, directional
        "max_vega_budget_pct": 1.5,
        "preferred_dte_min": 14,
        "preferred_dte_max": 45,
        "max_positions": 5,
    },
    "volatile": {
        "max_capital_deployed_pct": 40,
        "target_net_delta_pct": 15,     # reduce directional exposure
        "max_vega_budget_pct": 2.5,     # higher vega for vol plays
        "preferred_dte_min": 7,
        "preferred_dte_max": 30,
        "max_positions": 4,
    },
    "quiet": {
        "max_capital_deployed_pct": 50,
        "target_net_delta_pct": 10,
        "max_vega_budget_pct": 1.0,
        "preferred_dte_min": 21,
        "preferred_dte_max": 60,
        "max_positions": 6,
    },
}


@dataclass
class AllocationBudget:
    """Recommended allocation for the current regime."""
    regime_bucket: str
    max_capital: float
    max_delta_exposure: float
    max_vega_budget: float
    preferred_dte_range: tuple[int, int]
    max_positions: int
    remaining_capital: float
    remaining_slots: int


class AllocationEngine:
    """Regime-aware capital allocation."""

    def __init__(self, capital: float = 1_000_000):
        self._capital = capital

    def allocate(
        self,
        regime: str,
        current_deployed: float = 0,
        current_positions: int = 0,
    ) -> AllocationBudget:
        """
        Compute allocation budget for the current regime.

        Parameters
        ----------
        regime             : Regime name (e.g. "Bull_Trending")
        current_deployed   : Capital already deployed
        current_positions  : Number of open positions
        """
        from agents.drafting.strategy_selector import REGIME_BUCKET_MAP

        bucket = REGIME_BUCKET_MAP.get(regime, "quiet")
        profile = ALLOCATION_PROFILES.get(bucket, ALLOCATION_PROFILES["quiet"])

        max_cap = self._capital * profile["max_capital_deployed_pct"] / 100
        max_delta = self._capital * profile["target_net_delta_pct"] / 100
        max_vega = profile["max_vega_budget_pct"]
        max_pos = int(profile["max_positions"])
        dte_range = (int(profile["preferred_dte_min"]), int(profile["preferred_dte_max"]))

        remaining = max(0, max_cap - current_deployed)
        remaining_slots = max(0, max_pos - current_positions)

        logger.info(
            "Allocation for %s (bucket=%s): capital=%.0f/%.0f, slots=%d/%d",
            regime, bucket, current_deployed, max_cap, current_positions, max_pos,
        )

        return AllocationBudget(
            regime_bucket=bucket,
            max_capital=round(max_cap, 2),
            max_delta_exposure=round(max_delta, 2),
            max_vega_budget=max_vega,
            preferred_dte_range=dte_range,
            max_positions=max_pos,
            remaining_capital=round(remaining, 2),
            remaining_slots=remaining_slots,
        )
