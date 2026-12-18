"""
Deterministic Plan Generator.

Produces a complete 6-section trade plan from the outputs of the
quantitative pipeline (StrategySelector, StrikeSelector, PositionSizer).
No LLM dependency — pure template-based generation.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class TradePlanDocument:
    """Complete 6-section trade plan."""
    plan_id: str
    symbol: str

    # Section 1: Thesis
    thesis: str

    # Section 2: Entry
    entry_strategy: str
    entry_conditions: list[str]

    # Section 3: Exit
    exit_targets: list[str]
    stop_loss: str

    # Section 4: Risk
    max_loss: float
    risk_budget: float
    position_size: str
    risk_reward_ratio: float

    # Section 5: Execution
    legs: list[dict[str, Any]]
    execution_notes: list[str]

    # Section 6: Monitoring
    monitoring_checklist: list[str]


class PlanGenerator:
    """Build a deterministic 6-section trade plan."""

    def generate(
        self,
        symbol: str,
        bias: str,
        regime: str,
        strategy: str,
        legs: list[dict[str, Any]],
        max_loss: float,
        risk_budget: float,
        expected_return: float,
        confidence: float = 0.0,
        plan_id: str = "",
    ) -> TradePlanDocument:
        if not plan_id:
            import uuid
            plan_id = f"plan-{uuid.uuid4().hex[:8]}"

        rr = expected_return / max_loss if max_loss > 0 else 0

        # Section 1: Thesis
        thesis = (
            f"{bias.title()} bias on {symbol} in {regime} regime. "
            f"Strategy: {strategy.replace('_', ' ').title()}. "
            f"Confidence: {confidence:.0%}."
        )

        # Section 2: Entry
        strikes = [l.get("strike", 0) for l in legs]
        entry_strategy = f"Enter {strategy.replace('_', ' ')} at strikes {strikes}"
        entry_conditions = [
            f"Regime confirms {regime}",
            "Bid-ask spread < 2% of premium",
            "IV rank within acceptable range for strategy",
        ]

        # Section 3: Exit
        exit_targets = [
            f"Target profit: ₹{expected_return:,.0f} ({rr:.1f}x R:R)",
            "Close at 50% max profit if reached early",
            "Time-based exit: close 3 days before expiry",
        ]
        stop_loss = f"Max loss: ₹{max_loss:,.0f} (hard stop)"

        # Section 4: Risk
        position_size = f"{len(legs)} legs, max risk ₹{max_loss:,.0f}"

        # Section 5: Execution
        execution_notes = [
            "Execute all legs simultaneously (spread order)",
            "Use limit orders; no market orders",
            f"Verify OI > 500 lots at each strike",
        ]

        # Section 6: Monitoring
        monitoring_checklist = [
            f"Monitor {regime} regime for invalidation signals",
            "Track Greeks daily: delta drift, gamma risk near expiry",
            "Alert if underlying moves beyond 2σ from entry",
            "Review position at 50% profit / 70% max loss",
        ]

        logger.info("Generated plan %s: %s %s on %s", plan_id, bias, strategy, symbol)

        return TradePlanDocument(
            plan_id=plan_id,
            symbol=symbol,
            thesis=thesis,
            entry_strategy=entry_strategy,
            entry_conditions=entry_conditions,
            exit_targets=exit_targets,
            stop_loss=stop_loss,
            max_loss=max_loss,
            risk_budget=risk_budget,
            position_size=position_size,
            risk_reward_ratio=round(rr, 2),
            legs=legs,
            execution_notes=execution_notes,
            monitoring_checklist=monitoring_checklist,
        )
