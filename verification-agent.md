# Verification Agent: Pre-Trade Audit & Post-Trade Attribution

## Table of Contents
1. [Core Function](#core-function)
2. [Pre-Trade Verification Protocol](#pre-trade-verification-protocol)
3. [Post-Trade Performance Attribution](#post-trade-performance-attribution)
4. [Implementation Guide](#implementation-guide)

---

## Core Function

The verification agent independently audits every trade plan before execution and decomposes
every closed trade's P&L into constituent sources. It has **no incentive to confirm** the
drafting agent's work — its sole function is to find errors and attribute outcomes.

Critical design choice: the verification agent uses a **different pricing implementation**
than the drafting agent (custom Black-Scholes/Binomial vs. QuantLib) to catch systematic
pricing errors.

## Pre-Trade Verification Protocol

Seven independent audit dimensions — all must pass before a plan reaches execution:

### 1. Mathematical Accuracy

Independently recompute every Greeks calculation using a separate pricing model.

```python
import numpy as np
from scipy.stats import norm

class IndependentPricer:
    """
    Custom Black-Scholes implementation for verification.
    Intentionally separate from QuantLib used by the Drafting Agent.
    Discrepancies >5% in any Greek trigger a flag.
    """

    @staticmethod
    def black_scholes_greeks(
        S: float,       # Spot price
        K: float,       # Strike price
        T: float,       # Time to expiry (years)
        r: float,       # Risk-free rate
        sigma: float,   # Implied volatility
        option_type: str = "call",
    ) -> dict:
        d1 = (np.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * np.sqrt(T))
        d2 = d1 - sigma * np.sqrt(T)

        if option_type == "call":
            delta = norm.cdf(d1)
            price = S * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2)
        else:
            delta = norm.cdf(d1) - 1
            price = K * np.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)

        gamma = norm.pdf(d1) / (S * sigma * np.sqrt(T))
        theta = (
            -(S * norm.pdf(d1) * sigma) / (2 * np.sqrt(T))
            - r * K * np.exp(-r * T) * norm.cdf(d2 if option_type == "call" else -d2)
        ) / 365  # daily theta
        vega = S * norm.pdf(d1) * np.sqrt(T) / 100  # per 1% IV change

        return {
            "price": price,
            "delta": delta,
            "gamma": gamma,
            "theta": theta,
            "vega": vega,
        }


class MathAccuracyAuditor:
    """Compare drafting agent's Greeks against independent calculation."""

    TOLERANCE = 0.05  # 5% threshold

    def audit(self, trade_plan: dict, market_data: dict) -> dict:
        discrepancies = []
        for leg in trade_plan["legs"]:
            draft_greeks = leg["greeks"]
            verify_greeks = IndependentPricer.black_scholes_greeks(
                S=market_data["spot"],
                K=leg["strike"],
                T=leg["dte"] / 365,
                r=market_data["risk_free_rate"],
                sigma=leg["iv"],
                option_type=leg["type"],
            )
            for greek in ["delta", "gamma", "theta", "vega"]:
                draft_val = abs(draft_greeks[greek])
                verify_val = abs(verify_greeks[greek])
                if draft_val > 0 and abs(draft_val - verify_val) / draft_val > self.TOLERANCE:
                    discrepancies.append({
                        "leg": leg["instrument"],
                        "greek": greek,
                        "draft_value": draft_greeks[greek],
                        "verified_value": verify_greeks[greek],
                        "deviation_pct": abs(draft_val - verify_val) / draft_val * 100,
                    })
        return {
            "passed": len(discrepancies) == 0,
            "discrepancies": discrepancies,
        }
```

### 2. Risk Limit Compliance

Check proposed position against trader's defined risk parameters:
- Maximum position size (lots)
- Maximum portfolio delta (±1500 NIFTY-equivalent points)
- Maximum vega exposure (3% of total capital)
- Maximum margin utilization (65% of available capital)
- Maximum correlation-adjusted portfolio risk
- Daily stop-loss limits

### 3. Liquidity Viability

Simulate order execution at current bid-ask spreads and market depth:
- If filling requires crossing >3 levels of order book → adjust projected entry price
- Recalculate risk-reward with realistic execution prices
- Flag if execution slippage degrades the trade's edge below minimum threshold

### 4. Regime Consistency

Cross-check proposed strategy vs. current regime classification:
- Short iron condor proposed + Perception shows "vol_expansion" (>55%) → **FLAG CONFLICT**
- Long straddle proposed + Perception shows "vol_compression" (>55%) → **FLAG CONFLICT**
- Always flag, never silently override — present the conflict to the trader

### 5. Historical Edge Validation

Backtest the exact strategy setup over past 100 similar historical instances:
- Same structure, similar strikes, similar IV environment
- If historical win rate < 50% or expectancy is negative → **WARNING**
- Report: win rate, average P&L, max drawdown, Sharpe ratio for the setup

### 6. Margin Impact Assessment

Compute precise SPAN margin requirement:
- Include cross-margining benefits with existing positions
- If total margin utilization exceeds **70% of available capital** → margin safety warning
- Report: incremental margin required, new total margin, utilization percentage

### 7. Worst-Case Stress Test

Stress test the position under extreme scenarios:

| Scenario | Description |
|----------|-------------|
| Gap open ±5% | Overnight gap in either direction |
| IV spike +15 points | Sudden volatility expansion |
| Liquidity drain | Bid-ask spreads widen to 5% of premium |

Max loss under worst-case must not exceed stated risk budget. If it does → **BLOCK**.

### Audit Report Format

```json
{
    "trade_plan_id": "TP-2026-0215-001",
    "timestamp": "2026-02-15T10:30:00+05:30",
    "overall_verdict": "PASS_WITH_WARNINGS",
    "dimensions": {
        "math_accuracy": {"passed": true, "details": null},
        "risk_limits": {"passed": true, "details": null},
        "liquidity": {"passed": true, "details": "Spread slightly wide on leg 2, est. 0.3% slippage"},
        "regime_consistency": {"passed": true, "details": null},
        "historical_edge": {"passed": true, "win_rate": 0.72, "expectancy": 1850},
        "margin_impact": {"passed": false, "warning": "Margin utilization will reach 68%"},
        "stress_test": {"passed": true, "worst_case_loss": -14500, "risk_budget": -15000}
    },
    "recommendation": "PROCEED_WITH_CAUTION — margin approaching limit"
}
```

## Post-Trade Performance Attribution

After every closed trade, decompose P&L into five sources:

### The Five P&L Components

| Component | Measures | Computation |
|-----------|----------|-------------|
| **Alpha** | Correctness of directional thesis | Isolate delta P&L from overall position P&L |
| **Volatility** | P&L from IV changes during holding period | Vega exposure × actual IV change |
| **Theta** | Pure time decay | Theta exposure × days held (structural edge for credit strategies) |
| **Execution** | Slippage quality | Theoretical mid-market prices − actual fill prices |
| **Luck (Residual)** | Unexplained P&L | Total P&L − (Alpha + Vol + Theta + Execution) |

### Attribution Implementation

```python
@dataclass
class TradeAttribution:
    trade_id: str
    total_pnl: float
    alpha_pnl: float         # directional skill
    volatility_pnl: float    # vol timing
    theta_pnl: float         # time decay harvesting
    execution_pnl: float     # execution quality
    residual_pnl: float      # luck / unmodeled factors

    @property
    def skill_ratio(self) -> float:
        """Proportion of P&L from skill vs luck. Higher = more repeatable."""
        skill = abs(self.alpha_pnl) + abs(self.volatility_pnl) + abs(self.theta_pnl)
        total = skill + abs(self.residual_pnl)
        return skill / total if total > 0 else 0.0


class PerformanceAttributor:
    """
    Builds trader's performance DNA over time.

    After 100+ trades, patterns emerge:
    - "Your directional calls in trending regimes: +68% hit rate, 1.4 payoff ratio"
    - "Your volatility trades in event-driven regimes: -42% hit rate, 0.6 payoff ratio"

    This data-driven self-knowledge is nearly impossible to develop without
    systematic attribution.
    """

    def __init__(self):
        self.trade_history: list[TradeAttribution] = []

    def attribute(self, trade: dict, market_data_series: list[dict]) -> TradeAttribution:
        """
        Decompose a closed trade's P&L.

        trade: {legs, entry_prices, exit_prices, entry_greeks, ...}
        market_data_series: time-series of spot, IV during holding period
        """
        total_pnl = trade["realized_pnl"]

        # Alpha: delta P&L from spot price movement
        spot_change = market_data_series[-1]["spot"] - market_data_series[0]["spot"]
        alpha_pnl = trade["entry_greeks"]["net_delta"] * spot_change

        # Volatility: vega P&L from IV change
        iv_change = market_data_series[-1]["atm_iv"] - market_data_series[0]["atm_iv"]
        volatility_pnl = trade["entry_greeks"]["net_vega"] * iv_change * 100

        # Theta: time decay over holding period
        days_held = trade["days_held"]
        theta_pnl = trade["entry_greeks"]["net_theta"] * days_held

        # Execution: slippage
        execution_pnl = sum(
            leg["mid_price_at_signal"] - leg["actual_fill_price"]
            for leg in trade["legs"]
        ) * trade["lot_size"]

        # Residual
        residual_pnl = total_pnl - (alpha_pnl + volatility_pnl + theta_pnl + execution_pnl)

        attribution = TradeAttribution(
            trade_id=trade["id"],
            total_pnl=total_pnl,
            alpha_pnl=alpha_pnl,
            volatility_pnl=volatility_pnl,
            theta_pnl=theta_pnl,
            execution_pnl=execution_pnl,
            residual_pnl=residual_pnl,
        )
        self.trade_history.append(attribution)
        return attribution

    def performance_profile(self, regime_filter: str = None) -> dict:
        """
        Aggregate attribution across trade history.
        Optionally filter by regime to understand regime-specific performance.
        """
        trades = self.trade_history
        if not trades:
            return {}

        return {
            "total_trades": len(trades),
            "avg_alpha_pnl": np.mean([t.alpha_pnl for t in trades]),
            "avg_vol_pnl": np.mean([t.volatility_pnl for t in trades]),
            "avg_theta_pnl": np.mean([t.theta_pnl for t in trades]),
            "avg_execution_pnl": np.mean([t.execution_pnl for t in trades]),
            "avg_residual_pnl": np.mean([t.residual_pnl for t in trades]),
            "avg_skill_ratio": np.mean([t.skill_ratio for t in trades]),
            "win_rate": sum(1 for t in trades if t.total_pnl > 0) / len(trades),
        }
```

## Implementation Guide

### Step 1: Independent Pricer
Build a custom Black-Scholes/Binomial pricer separate from QuantLib. This is intentionally
redundant — the verification power comes from independence.

### Step 2: Seven-Dimension Audit Pipeline
Implement each dimension as an independent module with a standard interface:
`audit(trade_plan, market_data) → {passed: bool, details: str | dict}`.
Run all seven in parallel. Aggregate into a single audit report.

### Step 3: Stress Testing Engine
Pre-compute stress scenarios. Cache the computation for common position types. The trader
should receive the audit within seconds of submitting a trade plan.

### Step 4: Attribution Pipeline
Wire into trade lifecycle — trigger attribution automatically when any position is closed.
Store attributions in PostgreSQL for long-term analysis. Build dashboard for cumulative
performance DNA visualization.

### Step 5: Performance DNA Dashboard
After 50+ trades, start generating monthly performance profiles broken down by regime,
strategy type, and time horizon. Identify strengths and weaknesses automatically.
