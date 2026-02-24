"""
P&L Attribution — 5-Component Decomposition.

Decomposes position P&L into: delta, gamma, theta, vega, and residual.
Uses the independent OptionPricer for consistent valuation.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from agents.verification.pricer import OptionPricer

logger = logging.getLogger(__name__)


@dataclass
class AttributionResult:
    """5-component P&L decomposition for a position."""
    total_pnl: float
    delta_pnl: float
    gamma_pnl: float
    theta_pnl: float
    vega_pnl: float
    residual_pnl: float


class PnLAttribution:
    """Decompose P&L into Greeks-based components."""

    def __init__(self, r: float = 0.07):
        self._r = r
        self._pricer = OptionPricer()

    def decompose(
        self,
        legs: list[dict[str, Any]],
        old_spot: float,
        new_spot: float,
        old_iv: float,
        new_iv: float,
        old_tte: float,
        new_tte: float,
    ) -> AttributionResult:
        """
        Decompose P&L of a multi-leg position.

        Parameters
        ----------
        legs     : List of {action, instrument, strike, quantity}
        old_spot : Spot at position open
        new_spot : Spot now
        old_iv   : IV at open
        new_iv   : IV now
        old_tte  : Time to expiry at open (years)
        new_tte  : Time to expiry now (years)
        """
        ds = new_spot - old_spot
        dv = new_iv - old_iv
        dt = old_tte - new_tte  # time elapsed (positive)

        total_delta_pnl = 0.0
        total_gamma_pnl = 0.0
        total_theta_pnl = 0.0
        total_vega_pnl = 0.0
        total_actual_pnl = 0.0

        for leg in legs:
            strike = leg.get("strike", old_spot)
            qty = leg.get("quantity", 1)
            action = leg.get("action", "buy")
            opt_type = "call" if leg.get("instrument") == "call" else "put"
            sign = 1 if action == "buy" else -1

            # Greeks at the old point
            old_price = self._pricer.black_scholes(old_spot, strike, old_tte, self._r, old_iv, opt_type)
            new_price = self._pricer.black_scholes(new_spot, strike, new_tte, self._r, new_iv, opt_type)

            actual = (new_price.price - old_price.price) * qty * sign
            total_actual_pnl += actual

            # Attribution via Taylor expansion
            delta_contrib = old_price.delta * ds * qty * sign
            gamma_contrib = 0.5 * old_price.gamma * ds**2 * qty * sign
            theta_contrib = old_price.theta * dt * 365 * qty * sign  # theta is daily
            vega_contrib = old_price.vega * dv * 100 * qty * sign  # vega per 1% vol

            total_delta_pnl += delta_contrib
            total_gamma_pnl += gamma_contrib
            total_theta_pnl += theta_contrib
            total_vega_pnl += vega_contrib

        residual = total_actual_pnl - (total_delta_pnl + total_gamma_pnl + total_theta_pnl + total_vega_pnl)

        return AttributionResult(
            total_pnl=round(total_actual_pnl, 2),
            delta_pnl=round(total_delta_pnl, 2),
            gamma_pnl=round(total_gamma_pnl, 2),
            theta_pnl=round(total_theta_pnl, 2),
            vega_pnl=round(total_vega_pnl, 2),
            residual_pnl=round(residual, 2),
        )
