# Translation Agent: Regulatory, Research & Risk Communication Bridge

## Table of Contents
1. [Core Function](#core-function)
2. [Regulatory Translation](#regulatory-translation)
3. [Research Translation](#research-translation)
4. [Risk Reporting Translation](#risk-reporting-translation)
5. [Implementation Guide](#implementation-guide)

---

## Core Function

The translation agent bridges three communication gaps that cause friction in trading
operations: regulatory complexity, research-to-practice lag, and portfolio state communication.
It converts dense, specialized information into actionable intelligence for the trader and
clear narratives for stakeholders.

## Regulatory Translation

SEBI issues 50-80 circulars per year affecting F&O markets, covering margin requirements,
position limits, product specifications, and compliance obligations. Each circular requires
significant effort to translate into concrete trading implications.

### Monitoring Pipeline

The agent monitors:
- SEBI circular feeds (sebi.gov.in/sebiweb/home)
- NSCCL margin update notifications
- NSE exchange circulars
- Broker-specific implementation notices

### Three-Part Impact Assessment (within 30 minutes of publication)

**Part 1 — Position Impact**
How does this circular affect existing positions?

Example output:
> "New peak margin rules increase intraday margin requirement for BANKNIFTY short strangles
> by approximately 18%. Your current position at 52000-53000 range will require an additional
> ₹2.4L margin from next Monday."

**Part 2 — Strategy Impact**
Which strategy types become more or less viable?

Example output:
> "Increased margins for far-OTM option selling reduce the capital efficiency of wide iron
> condors. Narrower spreads or fewer lots are recommended to maintain target return-on-margin."

**Part 3 — System Updates Required**
Specific parameter changes needed across the agent mesh:

Example output:
> "Update margin calculation in position sizer to reflect new SPAN parameters effective
> March 1. Perception agent's IV percentile thresholds unchanged. Orchestrator's margin
> ceiling invariant may need adjustment from 65% to 60% given tighter margin environment."

### Implementation

```python
class RegulatoryTranslator:
    """
    Monitors SEBI circulars and translates into trading impact assessments.

    Pipeline:
    1. Scrape/ingest new circular from SEBI feed
    2. Extract key parameters (effective date, affected products, rule changes)
    3. Cross-reference with current portfolio positions
    4. Generate three-part impact assessment
    5. Identify system parameter updates required
    """

    def __init__(self, portfolio_state, agent_configs):
        self.portfolio = portfolio_state
        self.agent_configs = agent_configs

    def assess_circular(self, circular: dict) -> dict:
        """
        Process a new SEBI circular and generate impact assessment.

        circular: {
            "id": "SEBI/HO/MRD/2026/...",
            "date": "2026-02-10",
            "subject": "...",
            "content": "...",
            "effective_date": "2026-03-01",
            "affected_segments": ["F&O"],
        }
        """
        # Extract structured rule changes from circular text
        rule_changes = self._extract_rule_changes(circular["content"])

        # Part 1: Position impact
        position_impact = self._assess_position_impact(rule_changes)

        # Part 2: Strategy impact
        strategy_impact = self._assess_strategy_impact(rule_changes)

        # Part 3: System updates
        system_updates = self._identify_system_updates(rule_changes)

        return {
            "circular_id": circular["id"],
            "effective_date": circular["effective_date"],
            "position_impact": position_impact,
            "strategy_impact": strategy_impact,
            "system_updates": system_updates,
            "urgency": self._classify_urgency(rule_changes),
        }

    def _extract_rule_changes(self, content: str) -> list[dict]:
        """Use NLP to extract structured rule changes from circular text."""
        # Implementation: LLM-powered extraction of margin changes,
        # position limits, product specs, compliance requirements
        pass

    def _assess_position_impact(self, changes: list[dict]) -> list[dict]:
        """Cross-reference changes with current open positions."""
        impacts = []
        for position in self.portfolio.open_positions:
            for change in changes:
                if self._is_affected(position, change):
                    impacts.append({
                        "position": position.id,
                        "impact": self._compute_impact(position, change),
                        "action_required": self._recommend_action(position, change),
                    })
        return impacts

    def _assess_strategy_impact(self, changes: list[dict]) -> list[dict]:
        """Evaluate how changes affect viability of different strategy types."""
        pass

    def _identify_system_updates(self, changes: list[dict]) -> list[dict]:
        """Map rule changes to specific agent parameters that need updating."""
        pass
```

## Research Translation

Convert academic and practitioner research into implementable trading rules.

### Processing Pipeline

When a new paper on options microstructure, volatility modeling, or risk management is published:

1. **Extract core finding** — what does the paper demonstrate?
2. **Evaluate NSE applicability** — does this apply to Indian equity derivatives? What
   adjustments are needed for NSE market structure (lot sizes, margin rules, trading hours)?
3. **Identify target module** — which agent component should incorporate this finding?
4. **Draft implementation spec** — concrete parameters, thresholds, and testable hypotheses

### Example Translation

**Paper**: "Volatility Risk Premium and Options Return Predictability in the Indian Market"

**Translation output**:
> **Finding**: Selling ATM straddles on NIFTY harvests a volatility risk premium of 2.3% per
> month, with a Sharpe ratio of 0.85, but the strategy exhibits significant tail risk with
> maximum drawdown of 18%.
>
> **NSE Applicability**: Directly applicable. Lot size and margin requirements affect position
> sizing but not the signal.
>
> **Target Module**: Perception Agent — add IV-RV spread as a regime feature; Drafting Agent —
> add VRP-optimal entry threshold for premium selling strategies.
>
> **Implementation**: Enter short straddle when IV-RV spread exceeds 3.5% (1 std dev above
> median). Exit when spread compresses to <1%. Backtest on 5 years of NIFTY data, expect
> ~65% win rate with 0.7 payoff ratio.

## Risk Reporting Translation

For traders managing capital for others (family offices, prop desks, or personal accountability),
translate complex portfolio states into clear narratives.

### Real-Time Portfolio Narrative

Updated every 5 minutes during market hours. Converts 14 open positions across 3 strategies
in 2 underlyings into plain language:

**Example output**:
> "The portfolio is currently positioned for range-bound BANKNIFTY with a slight bullish tilt.
> Net exposure is equivalent to being long approximately 40% of a single BANKNIFTY future.
> The primary risk is a sudden move beyond the 51500-53200 range, which would trigger
> adjustment protocols. Time decay is working in our favor at ₹3,200 per day."

### Reporting Levels

| Audience | Content | Frequency |
|----------|---------|-----------|
| **Trader (self)** | Full Greeks, position-level detail, regime context | Real-time (every 5 min) |
| **Risk Manager** | Portfolio heat map, invariant utilization, stress tests | Every 30 minutes |
| **Stakeholder/Investor** | Performance summary, strategy narrative, risk outlook | Daily EOD + weekly digest |

### Narrative Generation

```python
class PortfolioNarrativeGenerator:
    """
    Converts complex portfolio state into human-readable narratives
    calibrated to the audience's sophistication level.
    """

    def generate_trader_narrative(self, portfolio_state: dict) -> str:
        """Full technical detail for the trader."""
        # Include: Greeks breakdown, position-level P&L, regime assessment,
        # upcoming events, adjustment recommendations
        pass

    def generate_stakeholder_narrative(self, portfolio_state: dict) -> str:
        """
        Plain-language summary for non-technical stakeholders.

        Rules:
        - No Greek letters — use "directional exposure" not "delta"
        - Express risk in rupees not percentages
        - Frame gains/losses relative to initial capital
        - Explain strategy rationale in one sentence
        - Lead with the bottom line (current P&L and outlook)
        """
        net_delta_equiv = portfolio_state["net_delta"]
        daily_theta = portfolio_state["net_theta"]
        total_pnl = portfolio_state["total_unrealized_pnl"]
        primary_risk = portfolio_state["primary_risk_description"]

        # Template-based generation with contextual fills
        narrative = (
            f"Current portfolio value: ₹{portfolio_state['total_value']:,.0f} "
            f"({'up' if total_pnl >= 0 else 'down'} ₹{abs(total_pnl):,.0f} "
            f"since inception). "
            f"The portfolio earns approximately ₹{daily_theta:,.0f} per day from "
            f"time decay in our favor. "
            f"Primary risk: {primary_risk}. "
            f"All positions are within defined risk limits."
        )
        return narrative

    def generate_daily_report(self, portfolio_state: dict, trade_log: list) -> dict:
        """
        End-of-day report combining performance, attribution, and outlook.
        """
        return {
            "date": portfolio_state["date"],
            "daily_pnl": portfolio_state["daily_pnl"],
            "cumulative_pnl": portfolio_state["cumulative_pnl"],
            "trades_executed": len(trade_log),
            "regime": portfolio_state["current_regime"],
            "narrative": self.generate_stakeholder_narrative(portfolio_state),
            "next_day_outlook": self._generate_outlook(portfolio_state),
        }
```

## Implementation Guide

### Step 1: Regulatory Monitor
Build a SEBI circular scraper that checks for new publications every 30 minutes. Parse circular
text using an LLM to extract structured rule changes. Store in a searchable database.

### Step 2: Impact Assessment Engine
Cross-reference extracted changes with current portfolio, strategy library, and agent
configurations. Generate three-part assessments automatically. Flag high-urgency changes for
immediate trader notification.

### Step 3: Research Pipeline
Set up feeds from SSRN, arXiv (q-fin), and practitioner journals. Use an LLM to screen papers
for relevance to NSE F&O trading. Queue relevant papers for full translation processing.

### Step 4: Narrative Generator
Build template-based narrative generation with contextual fills from portfolio state. Calibrate
language to audience level. Test with actual stakeholders to validate clarity.

### Step 5: Multi-Channel Delivery
Implement delivery across channels: dashboard (real-time), email (daily/weekly), push
notifications (urgent), and PDF reports (monthly). Each channel has appropriate formatting
and level of detail.
