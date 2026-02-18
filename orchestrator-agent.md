# Orchestrator Agent: Portfolio-Level Strategy Sequencing

## Table of Contents
1. [Core Function](#core-function)
2. [Portfolio Invariants](#portfolio-invariants)
3. [Strategy Allocation by Regime](#strategy-allocation-by-regime)
4. [Automated Adjustment Protocol](#automated-adjustment-protocol)
5. [Implementation Guide](#implementation-guide)

---

## Core Function

The orchestrator manages the portfolio **as a system** rather than a collection of individual
trades. It maintains portfolio-level invariants that no individual agent can override, sequences
strategy deployment based on regime classifications, and manages capital allocation across
strategy buckets.

## Portfolio Invariants

Hard constraints enforced at the portfolio level:

| Invariant | Limit | Rationale |
|-----------|-------|-----------|
| **Net Delta** | ±1500 NIFTY-equivalent points | Prevents unintended directional exposure |
| **Net Vega** | ≤3% of total capital | Prevents catastrophic IV spike/collapse losses |
| **Margin Ceiling** | ≤65% of available capital | Buffer for adverse MTM moves & margin changes |
| **Strategy Concentration** | ≤40% of risk budget per strategy type | Prevents overexposure to single payoff profile |
| **Daily P&L Stop** | -2% of capital in a single day | Mandatory cooling period, all positions reviewed |

### Invariant Enforcement Logic

```python
from dataclasses import dataclass

@dataclass
class PortfolioLimits:
    max_net_delta: float = 1500        # NIFTY-equivalent points
    max_net_vega_pct: float = 0.03     # % of total capital
    max_margin_utilization: float = 0.65
    max_strategy_concentration: float = 0.40
    daily_loss_stop_pct: float = 0.02

class PortfolioInvariantChecker:
    """
    Enforces hard constraints at the portfolio level.
    No individual agent can override these limits.
    """

    def __init__(self, limits: PortfolioLimits, total_capital: float):
        self.limits = limits
        self.total_capital = total_capital

    def check_new_position(
        self,
        current_portfolio: dict,
        proposed_position: dict,
    ) -> dict:
        """
        Validate a proposed new position against portfolio invariants.

        Returns:
        {
            "allowed": bool,
            "violations": [{"invariant": str, "current": float, "limit": float, "after": float}],
            "warnings": [str],
            "suggested_adjustments": [str],
        }
        """
        violations = []
        warnings = []
        adjustments = []

        # Delta check
        new_delta = current_portfolio["net_delta"] + proposed_position["net_delta"]
        if abs(new_delta) > self.limits.max_net_delta:
            violations.append({
                "invariant": "net_delta",
                "current": current_portfolio["net_delta"],
                "limit": self.limits.max_net_delta,
                "after": new_delta,
            })
            adjustments.append(
                f"Reduce position delta or add delta-neutralizing hedge "
                f"(need to offset {abs(new_delta) - self.limits.max_net_delta:.0f} delta)"
            )

        # Vega check
        new_vega = current_portfolio["net_vega"] + proposed_position["net_vega"]
        vega_pct = abs(new_vega) / self.total_capital
        if vega_pct > self.limits.max_net_vega_pct:
            violations.append({
                "invariant": "net_vega",
                "current_pct": current_portfolio["net_vega"] / self.total_capital,
                "limit_pct": self.limits.max_net_vega_pct,
                "after_pct": vega_pct,
            })

        # Margin check
        new_margin = current_portfolio["total_margin"] + proposed_position["margin_required"]
        margin_util = new_margin / self.total_capital
        if margin_util > self.limits.max_margin_utilization:
            violations.append({
                "invariant": "margin_ceiling",
                "current_util": current_portfolio["total_margin"] / self.total_capital,
                "limit": self.limits.max_margin_utilization,
                "after_util": margin_util,
            })

        # Strategy concentration check
        strategy_type = proposed_position["strategy_type"]
        strategy_risk = current_portfolio.get("risk_by_strategy", {})
        current_risk = strategy_risk.get(strategy_type, 0)
        new_risk = current_risk + proposed_position["max_risk"]
        total_risk_budget = current_portfolio.get("total_risk_budget", self.total_capital * 0.1)
        if total_risk_budget > 0 and new_risk / total_risk_budget > self.limits.max_strategy_concentration:
            warnings.append(
                f"Strategy '{strategy_type}' would consume "
                f"{new_risk/total_risk_budget:.0%} of risk budget (limit: "
                f"{self.limits.max_strategy_concentration:.0%})"
            )

        # Daily P&L check
        daily_pnl_pct = current_portfolio.get("daily_pnl", 0) / self.total_capital
        if daily_pnl_pct < -self.limits.daily_loss_stop_pct:
            violations.append({
                "invariant": "daily_pnl_stop",
                "current_pnl_pct": daily_pnl_pct,
                "limit": -self.limits.daily_loss_stop_pct,
            })
            adjustments.append(
                "Daily loss limit breached. Mandatory cooling period: "
                "no new positions for 60 minutes. Review all existing positions."
            )

        return {
            "allowed": len(violations) == 0,
            "violations": violations,
            "warnings": warnings,
            "suggested_adjustments": adjustments,
        }
```

## Strategy Allocation by Regime

The orchestrator dynamically shifts capital across four strategy buckets based on the Perception
Agent's regime classification:

| Strategy Bucket | Trending Bull | Trending Bear | Range-Bound | Vol Expansion | Vol Compression | Event-Driven |
|----------------|:---:|:---:|:---:|:---:|:---:|:---:|
| **Directional** | 50% | 50% | 10% | 20% | 10% | 15% |
| **Premium Selling** | 20% | 20% | 55% | 5% | 60% | 10% |
| **Volatility** | 10% | 10% | 10% | 55% | 10% | 45% |
| **Hedging/Protective** | 20% | 20% | 25% | 20% | 20% | 30% |

These allocations are guidelines, not rigid rules. The orchestrator adjusts based on regime
confidence — high confidence (>80%) applies full allocation shift; moderate confidence (60-80%)
blends between current and target allocation.

## Automated Adjustment Protocol

When the Perception Agent signals a regime transition, the orchestrator executes three phases:

### Phase 1 — Risk Reduction (0-15 minutes)

- Identify positions **incompatible** with the emerging regime
- Compute optimal closure sequence (most-at-risk positions first)
- Generate executable orders for immediate risk reduction
- Priority: protect capital first, optimize later

### Phase 2 — Rebalancing (15-60 minutes)

- Assess surviving positions for hedging adjustments
- Bring delta and vega exposure within new regime-appropriate limits
- Add strategic hedges where needed (e.g., protective puts if transitioning from range-bound to
  trending bear)

### Phase 3 — Redeployment (1-4 hours)

- Allocate freed capital to strategies appropriate for the emerging regime
- Invoke the Drafting Agent with new regime context to construct replacement positions
- Submit new plans through the Verification Agent before execution

### Adjustment Engine Implementation

```python
class RegimeAdjustmentEngine:
    """
    Manages the three-phase portfolio adjustment when regime changes.
    """

    def __init__(self, portfolio, perception_agent, drafting_agent, verification_agent):
        self.portfolio = portfolio
        self.perception = perception_agent
        self.drafting = drafting_agent
        self.verification = verification_agent

    def on_regime_transition(self, new_regime: str, confidence: float):
        """
        Triggered by Perception Agent's Tier 1 alert.
        Orchestrates the three-phase adjustment protocol.
        """
        # Phase 1: Identify incompatible positions
        incompatible = self._find_incompatible_positions(new_regime)
        closure_orders = self._generate_closure_sequence(incompatible)

        # Phase 2: Compute hedge adjustments for surviving positions
        surviving = [p for p in self.portfolio.positions if p not in incompatible]
        hedge_orders = self._compute_hedge_adjustments(surviving, new_regime)

        # Phase 3: Generate new positions for freed capital
        freed_capital = sum(p.margin_required for p in incompatible)
        new_allocation = self._compute_regime_allocation(new_regime, freed_capital)
        new_plans = []
        for bucket, capital in new_allocation.items():
            plan = self.drafting.construct(
                regime=new_regime,
                strategy_bucket=bucket,
                risk_budget=capital,
            )
            audit = self.verification.audit(plan)
            if audit["overall_verdict"] in ("PASS", "PASS_WITH_WARNINGS"):
                new_plans.append(plan)

        return {
            "phase_1_closures": closure_orders,
            "phase_2_hedges": hedge_orders,
            "phase_3_new_positions": new_plans,
        }

    def _find_incompatible_positions(self, new_regime: str) -> list:
        """
        Regime-strategy compatibility matrix.
        E.g., short strangles are incompatible with vol_expansion regime.
        """
        incompatibility_map = {
            "vol_expansion": ["short_strangle", "short_straddle", "iron_butterfly", "naked_sell"],
            "trending_bull": ["naked_call_sell", "bear_put_spread"],
            "trending_bear": ["naked_put_sell", "bull_call_spread"],
            "event_driven": ["short_strangle", "short_straddle"],
        }
        incompatible_types = incompatibility_map.get(new_regime, [])
        return [
            p for p in self.portfolio.positions
            if p.strategy_type in incompatible_types
        ]

    def _generate_closure_sequence(self, positions: list) -> list:
        """Order by risk severity — highest risk closed first."""
        return sorted(positions, key=lambda p: p.current_risk, reverse=True)

    def _compute_hedge_adjustments(self, positions: list, new_regime: str) -> list:
        """Compute delta/vega adjustments needed for surviving positions."""
        # Implementation: compute target Greeks for new regime, diff against current
        pass

    def _compute_regime_allocation(self, regime: str, capital: float) -> dict:
        """Apply regime allocation percentages to freed capital."""
        # Use the allocation table from above
        pass
```

## Implementation Guide

### Step 1: Portfolio State Manager
Build a real-time portfolio state tracker that aggregates all open positions' Greeks, margin,
and risk metrics. Update on every market tick. Store in Redis for fast access by all agents.

### Step 2: Invariant Checker
Implement the five invariants as a validation layer that wraps every position-changing action
(new trade, adjustment, closure). Make it impossible to bypass.

### Step 3: Regime Allocation Engine
Build the dynamic allocation system. Start with the lookup table, then add blending logic
for moderate-confidence regime transitions. Backtest allocation shifts against historical
regime transitions.

### Step 4: Adjustment Protocol
Wire the three-phase adjustment to the Perception Agent's Tier 1 alerts. Phase 1 should
execute automatically (risk reduction); Phases 2 and 3 should require human approval.

### Step 5: Daily Reporting
Generate end-of-day portfolio reports: current regime, allocation vs. target, invariant
headroom, position-level Greeks contribution, and next-day risk outlook.
