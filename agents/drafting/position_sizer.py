"""
Position Sizing Engine.

Modified Kelly criterion with portfolio heat check for prudent lot sizing.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class SizingResult:
    """Result of position sizing calculation."""
    lots: int
    risk_per_lot: float
    total_risk: float
    kelly_fraction: float
    portfolio_heat_pct: float
    capped: bool  # True if size was reduced by heat cap
    rationale: str


class PositionSizer:
    """
    Calculate optimal position size using modified (half-) Kelly
    with a portfolio heat cap.
    """

    def __init__(
        self,
        kelly_fraction: float = 0.5,
        max_portfolio_heat_pct: float = 6.0,
        max_single_trade_pct: float = 2.0,
    ):
        """
        Parameters
        ----------
        kelly_fraction : float
            Fraction of full Kelly to use (default 0.5 = half-Kelly).
        max_portfolio_heat_pct : float
            Maximum total portfolio risk as % of capital.
        max_single_trade_pct : float
            Maximum risk for a single trade as % of capital.
        """
        self._kelly_frac = kelly_fraction
        self._max_heat_pct = max_portfolio_heat_pct
        self._max_single_pct = max_single_trade_pct

    def calculate_size(
        self,
        capital: float,
        risk_per_lot: float,
        win_rate: float = 0.55,
        avg_win_loss_ratio: float = 1.5,
        current_heat_pct: float = 0.0,
    ) -> SizingResult:
        """
        Calculate the number of lots to trade.

        Parameters
        ----------
        capital            – Total portfolio capital.
        risk_per_lot       – Maximum loss per lot in currency units.
        win_rate           – Estimated probability of profit (0-1).
        avg_win_loss_ratio – Average win / average loss.
        current_heat_pct   – Current portfolio risk as % of capital.
        """
        if capital <= 0 or risk_per_lot <= 0:
            return SizingResult(
                lots=0, risk_per_lot=risk_per_lot, total_risk=0,
                kelly_fraction=0, portfolio_heat_pct=current_heat_pct,
                capped=False, rationale="Invalid capital or risk_per_lot",
            )

        # --- Kelly criterion ---
        # f* = (p * b - q) / b   where p=win_rate, q=1-p, b=win/loss ratio
        p = max(0.01, min(0.99, win_rate))
        q = 1.0 - p
        b = max(0.01, avg_win_loss_ratio)
        kelly_full = (p * b - q) / b
        kelly_full = max(0, kelly_full)  # never negative

        kelly_adj = kelly_full * self._kelly_frac
        kelly_risk = capital * kelly_adj

        # --- Single trade cap ---
        max_single_risk = capital * (self._max_single_pct / 100)
        allowed_risk = min(kelly_risk, max_single_risk)

        # --- Portfolio heat cap ---
        remaining_heat = max(0, self._max_heat_pct - current_heat_pct) / 100 * capital
        capped = False
        if allowed_risk > remaining_heat:
            allowed_risk = remaining_heat
            capped = True

        lots = max(0, int(allowed_risk / risk_per_lot))
        total_risk = lots * risk_per_lot
        new_heat = current_heat_pct + (total_risk / capital * 100) if capital > 0 else 0

        rationale = (
            f"Kelly={kelly_full:.3f}→half={kelly_adj:.3f} | "
            f"risk_budget={allowed_risk:.0f} | "
            f"lots={lots} @ {risk_per_lot:.0f}/lot | "
            f"heat={new_heat:.1f}%/{self._max_heat_pct:.1f}%"
        )
        if capped:
            rationale += " [HEAT-CAPPED]"

        logger.info("Position sizing: %s", rationale)

        return SizingResult(
            lots=lots,
            risk_per_lot=risk_per_lot,
            total_risk=total_risk,
            kelly_fraction=round(kelly_adj, 4),
            portfolio_heat_pct=round(new_heat, 2),
            capped=capped,
            rationale=rationale,
        )
