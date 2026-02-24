"""
Three-Phase Adjustment Protocol.

Handles regime transitions with a structured three-phase response:
  Phase 1 (0-15 min):  Risk reduction — close incompatible positions
  Phase 2 (15-60 min): Rebalancing — hedge surviving positions
  Phase 3 (1-4 hr):    Redeployment — new positions for new regime
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


# Which strategies are compatible with each regime bucket
REGIME_COMPATIBLE_STRATEGIES: dict[str, set[str]] = {
    "trending": {
        "bull_call_spread", "bear_put_spread", "defined_risk_vertical",
        "calendar_spread", "ratio_spread", "jade_lizard",
    },
    "volatile": {
        "long_straddle", "long_strangle", "bear_put_spread", "bull_call_spread",
        "defined_risk_vertical", "jade_lizard",
    },
    "quiet": {
        "iron_condor", "iron_butterfly", "calendar_spread",
        "defined_risk_vertical",
    },
}


@dataclass
class AdjustmentAction:
    """A single adjustment action."""
    phase: int  # 1, 2, or 3
    action: str  # "close", "hedge", "open"
    plan_id: str | None
    description: str
    urgency: str  # "immediate", "soon", "planned"


@dataclass
class AdjustmentPlan:
    """Full three-phase adjustment plan for a regime transition."""
    old_regime: str
    new_regime: str
    actions: list[AdjustmentAction] = field(default_factory=list)
    phase1_count: int = 0
    phase2_count: int = 0
    phase3_count: int = 0


class AdjustmentProtocol:
    """Generate three-phase adjustment plans for regime transitions."""

    @staticmethod
    def _bucket_regime(regime: str) -> str:
        from agents.drafting.strategy_selector import REGIME_BUCKET_MAP
        return REGIME_BUCKET_MAP.get(regime, "quiet")

    def generate_adjustments(
        self,
        old_regime: str,
        new_regime: str,
        positions: dict[str, dict[str, Any]],
        snapshot: dict[str, Any] | None = None,
    ) -> AdjustmentPlan:
        """
        Generate a three-phase adjustment plan.

        Parameters
        ----------
        old_regime  : Previous regime name (e.g. "Bull_Trending")
        new_regime  : New regime name
        positions   : dict of plan_id → {strategy, symbol, legs, ...}
        snapshot    : Current portfolio snapshot (optional)
        """
        new_bucket = self._bucket_regime(new_regime)
        compatible = REGIME_COMPATIBLE_STRATEGIES.get(new_bucket, set())

        actions: list[AdjustmentAction] = []

        # --- Phase 1: Risk reduction (close incompatible) ---
        for plan_id, pos in positions.items():
            strategy = pos.get("strategy", "")
            if strategy not in compatible:
                actions.append(AdjustmentAction(
                    phase=1,
                    action="close",
                    plan_id=plan_id,
                    description=f"Close {strategy} for {pos.get('symbol', '?')} — incompatible with {new_regime}",
                    urgency="immediate",
                ))

        # --- Phase 2: Rebalancing (hedge survivors) ---
        surviving = [pid for pid in positions if positions[pid].get("strategy", "") in compatible]
        if surviving and snapshot:
            net_delta = snapshot.get("net_delta", 0)
            if abs(net_delta) > 200:
                actions.append(AdjustmentAction(
                    phase=2,
                    action="hedge",
                    plan_id=None,
                    description=f"Delta-hedge portfolio (net Δ={net_delta:.0f}) with futures or ATM options",
                    urgency="soon",
                ))

        # --- Phase 3: Redeployment ---
        actions.append(AdjustmentAction(
            phase=3,
            action="open",
            plan_id=None,
            description=f"Deploy new positions suited for {new_regime} (bucket={new_bucket})",
            urgency="planned",
        ))

        p1 = sum(1 for a in actions if a.phase == 1)
        p2 = sum(1 for a in actions if a.phase == 2)
        p3 = sum(1 for a in actions if a.phase == 3)

        logger.info(
            "Adjustment plan %s→%s: Phase1=%d closes, Phase2=%d hedges, Phase3=%d deploys",
            old_regime, new_regime, p1, p2, p3,
        )

        return AdjustmentPlan(
            old_regime=old_regime,
            new_regime=new_regime,
            actions=actions,
            phase1_count=p1,
            phase2_count=p2,
            phase3_count=p3,
        )
