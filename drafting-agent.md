# Drafting Agent: Trade Thesis & Position Architect

## Table of Contents
1. [Core Function](#core-function)
2. [Input Protocol](#input-protocol)
3. [Position Construction Logic](#position-construction-logic)
4. [Strike Selection Algorithm](#strike-selection-algorithm)
5. [Position Sizing via Modified Kelly](#position-sizing-via-modified-kelly)
6. [Trade Plan Output Format](#trade-plan-output-format)
7. [Implementation Guide](#implementation-guide)

---

## Core Function

The drafting agent converts a trader's market view into a **fully executable position**. The
trader provides intent; the agent provides structure. It bridges the gap between "I think
BANKNIFTY will move 500 points this week" and a complete trade plan with specific strikes,
quantities, entry prices, stop losses, adjustment triggers, and profit targets.

## Input Protocol

The trader provides five parameters (structured form or natural language):

| Parameter | Values | Notes |
|-----------|--------|-------|
| **Directional Bias** | Bullish / Bearish / Neutral / Vol-Long / Vol-Short | Can qualify with conviction: High / Medium / Low |
| **Underlying & Expiry** | NIFTY / BANKNIFTY / FINNIFTY + target expiry | Current weekly, next weekly, current monthly, specific date |
| **Risk Budget** | Max loss in ₹ or % of capital | Hard constraint governing all position sizing |
| **Time Horizon** | Intraday / 1-3 days / 1 week / expiry-to-expiry / 2-4 weeks | Determines expiry selection and theta management |
| **Regime Context** | *Auto-fed from Perception Agent* | Current regime classification — trader doesn't specify this |

## Position Construction Logic

### Strategy Selection Matrix

Map the combination of (bias × regime × time horizon × conviction) to optimal strategy:

| Bias | Regime | Time Horizon | Strategy |
|------|--------|-------------|----------|
| Bullish + High conviction | Trending Bull | 1 week+ | Long ATM call or bull call spread |
| Bullish + Medium conviction | Range-Bound | 1-3 days | Put credit spread (OTM) |
| Bullish + Low conviction | Vol Compression | Expiry-to-expiry | Short put (cash-secured) |
| Bearish + High conviction | Trending Bear | 1 week+ | Long ATM put or bear put spread |
| Bearish + Medium conviction | Range-Bound | 1-3 days | Call credit spread (OTM) |
| Neutral | Range-Bound | 1 week | Iron condor or short strangle |
| Neutral | Vol Compression | Expiry-to-expiry | Iron butterfly or short straddle |
| Vol-Long | Vol Expansion | 1-3 days | Long straddle or long strangle |
| Vol-Long | Event-Driven | Through event | Calendar spread or ratio back spread |
| Vol-Short | Vol Compression | 1 week | Short straddle or short strangle |
| Vol-Short | Range-Bound | Expiry-to-expiry | Iron condor (wide wings) |

### Regime Override Rules

The regime context acts as a safety filter:
- If the trader says "Neutral" but Perception shows "Vol Expansion" (>55% probability), warn
  that selling premium carries elevated risk and suggest protective modifications
- If the trader says "Vol-Short" but Perception shows "Event-Driven", suggest calendar spreads
  instead of naked premium selling
- Never silently override — always explain the conflict and recommend adjustments

## Strike Selection Algorithm

Once strategy type is selected, use the current IV surface from the Perception Agent:

### 1. Delta Targeting (not moneyness)

Select strikes by delta rather than distance from spot. A "30-delta call" maintains consistent
probability exposure regardless of where the underlying trades or what IV is doing.

```python
def select_strikes_by_delta(
    option_chain: list[dict],
    target_delta: float,
    side: str,  # "call" or "put"
    tolerance: float = 0.03,
) -> dict:
    """
    Find the strike closest to target delta.
    Consistent probability exposure vs. fixed-point OTM selection.
    """
    candidates = [
        opt for opt in option_chain
        if opt["type"] == side
        and abs(abs(opt["delta"]) - target_delta) <= tolerance
    ]
    if not candidates:
        # Widen tolerance or return closest available
        candidates = sorted(
            [opt for opt in option_chain if opt["type"] == side],
            key=lambda x: abs(abs(x["delta"]) - target_delta),
        )
    return candidates[0] if candidates else None
```

### 2. IV Skew Exploitation

Identify strikes where IV is mispriced relative to the SABR surface:
- **Overpriced strikes** (observed IV > model IV): good to sell
- **Underpriced strikes** (observed IV < model IV): good to buy
- Strategy benefits from both directional movement and volatility mean-reversion

### 3. Liquidity Filtering

Hard filters before strike selection:
- Bid-ask spread must not exceed **2% of option premium**
- Open interest minimum: **1 lakh contracts** for NIFTY (lower for BANKNIFTY/FINNIFTY)
- Strikes failing liquidity filters are excluded; the agent prioritizes tightest markets

### 4. Gamma-Theta Optimization (for neutral strategies)

Optimize gamma/theta ratio to maximize daily premium collection relative to the adverse move
required to breach breakevens. Use the current IV surface, not theoretical flat-vol assumptions.

## Position Sizing via Modified Kelly Criterion

### Step 1: Win Rate Estimation

Using 3 years of historical backtesting for the specific strategy type in the current regime:
- Short iron condor in vol-compression regime → historical win rate ~72%
- Long straddle in vol-expansion regime → historical win rate ~55%

### Step 2: Payoff Ratio

Average winning P&L ÷ Average losing P&L:
- Credit strategies: typically < 1.0 (small frequent wins, occasional large losses)
- Debit strategies: typically > 1.0 (occasional large wins, frequent small losses)

### Step 3: Kelly Fraction

```python
def modified_kelly(
    win_rate: float,
    payoff_ratio: float,
    kelly_fraction: float = 0.25,  # 0.25 to 0.5 of full Kelly
) -> float:
    """
    f* = (p * b - q) / b
    where p = win_rate, q = 1-p, b = payoff_ratio

    Apply fractional Kelly (typically 25-50% of full Kelly) to account for
    estimation error and avoid devastating effects of over-sizing.
    """
    p = win_rate
    q = 1 - p
    b = payoff_ratio

    full_kelly = (p * b - q) / b
    full_kelly = max(0.0, full_kelly)  # Never negative sizing

    return full_kelly * kelly_fraction
```

### Step 4: Portfolio Heat Check

Before finalizing size:
- If existing positions consume >60% of risk budget → further reduce new position size
- No single position allowed to exceed **5% of total capital** at risk
- Check margin impact — will the new position push total margin above 70%?

## Trade Plan Output Format

The agent produces a complete, executable document:

```
═══════════════════════════════════════════════════════════
                    TRADE PLAN — [ID]
═══════════════════════════════════════════════════════════

1. TRADE THESIS
   One-paragraph market view + regime context supporting it.

2. POSITION STRUCTURE
   Exact instruments:
   • Leg 1: Sell 1 lot BANKNIFTY 25 Feb 52000 CE @ 280
   • Leg 2: Buy 1 lot BANKNIFTY 25 Feb 52500 CE @ 120
   • Net Credit: ₹4,800 per lot (₹160 × 30 qty)

3. GREEKS PROFILE AT ENTRY
   | Greek | Per Lot | Dollar Equiv |
   | Delta | -0.18   | -₹2,700     |
   | Gamma | -0.002  | -₹45        |
   | Theta | +0.35   | +₹525/day   |
   | Vega  | -0.12   | -₹1,800     |

4. PAYOFF DIAGRAM
   • Max Profit: ₹4,800 (if BANKNIFTY < 52000 at expiry)
   • Max Loss: ₹10,200 (if BANKNIFTY > 52500 at expiry)
   • Breakeven: 52160
   • Probability of Profit: 68% (from current IV)

5. RISK MANAGEMENT RULES
   • Stop Loss: Exit if position loss exceeds 1.5× premium collected (₹7,200)
   • Profit Target: Exit at 50% of max profit (₹2,400)
   • Time Stop: Exit if <3 DTE with >50% of risk remaining
   • Adjustment Trigger: If delta exceeds ±0.30, roll the tested side

6. SCENARIO ANALYSIS
   | Scenario          | P&L Impact |
   | Underlying +2%    | -₹3,200   |
   | Underlying -2%    | +₹2,100   |
   | IV +5 points      | -₹900     |
   | IV -5 points      | +₹900     |
   | 3 days time decay  | +₹1,575   |

═══════════════════════════════════════════════════════════
```

## Implementation Guide

### Step 1: Strategy Selection Engine
Build the decision tree mapping (bias, regime, time, conviction) → strategy type.
Start with the matrix above and expand with backtested edge data.

### Step 2: Greeks Calculator
Use QuantLib for pricing. Compute all Greeks per leg and aggregate for the full position.
Use the IV surface from Perception (not flat vol) for accurate Greeks.

### Step 3: Payoff & Scenario Engine
Build a payoff calculator that handles multi-leg positions. Compute breakevens, max P&L,
and probability of profit using the current IV surface. Run scenario analysis across ±2%
underlying, ±5pt IV, and 3-day theta.

### Step 4: Position Sizer
Implement modified Kelly with historical backtesting integration. Wire in portfolio heat
check against current positions (from Orchestrator).

### Step 5: Trade Plan Generator
Template engine that produces the structured output. Include all six sections. Make it
copy-paste ready for the trader's execution platform.
