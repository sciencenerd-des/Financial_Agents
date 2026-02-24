"""
Portfolio State Manager.

Tracks open positions with per-leg Greeks and provides aggregated
portfolio snapshots for invariant checking and risk management.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from agents.verification.pricer import OptionPricer

logger = logging.getLogger(__name__)


@dataclass
class PositionLeg:
    """A single option leg within a tracked position."""
    plan_id: str
    symbol: str
    action: str        # "buy" or "sell"
    instrument: str    # "call" or "put"
    strike: float
    quantity: int
    iv: float
    tte: float
    delta: float = 0.0
    gamma: float = 0.0
    vega: float = 0.0
    theta: float = 0.0
    market_value: float = 0.0


@dataclass
class PortfolioSnapshot:
    """Aggregated portfolio state."""
    net_delta: float = 0.0
    net_gamma: float = 0.0
    net_vega: float = 0.0
    net_theta: float = 0.0
    total_market_value: float = 0.0
    position_count: int = 0
    margin_utilization: float = 0.0
    daily_pnl: float = 0.0
    symbols: list[str] = field(default_factory=list)
    concentration: dict[str, float] = field(default_factory=dict)  # symbol → % of portfolio


class PortfolioStateManager:
    """Tracks positions and aggregates Greeks in real time."""

    def __init__(self, capital: float = 1_000_000, r: float = 0.07):
        self._capital = capital
        self._r = r
        self._pricer = OptionPricer()
        self._positions: dict[str, list[PositionLeg]] = {}  # plan_id → legs

    @property
    def position_count(self) -> int:
        return len(self._positions)

    def add_position(
        self,
        plan_id: str,
        symbol: str,
        legs: list[dict[str, Any]],
        spot: float,
        iv: float = 0.20,
        tte: float = 7 / 365,
    ) -> None:
        """Add a new position from a trade plan's legs."""
        tracked_legs: list[PositionLeg] = []

        for leg in legs:
            strike = leg.get("strike", spot)
            qty = leg.get("quantity", 1)
            action = leg.get("action", "buy")
            instrument = leg.get("instrument", "call")
            leg_iv = leg.get("iv", iv)

            opt_type = "call" if instrument == "call" else "put"
            pricing = self._pricer.black_scholes(spot, strike, tte, self._r, leg_iv, opt_type)

            sign = 1 if action == "buy" else -1
            tracked_legs.append(PositionLeg(
                plan_id=plan_id,
                symbol=symbol,
                action=action,
                instrument=instrument,
                strike=strike,
                quantity=qty,
                iv=leg_iv,
                tte=tte,
                delta=pricing.delta * qty * sign,
                gamma=pricing.gamma * qty * sign,
                vega=pricing.vega * qty * sign,
                theta=pricing.theta * qty * sign,
                market_value=pricing.price * qty * sign,
            ))

        self._positions[plan_id] = tracked_legs
        logger.info("Added position %s: %d legs for %s", plan_id, len(tracked_legs), symbol)

    def remove_position(self, plan_id: str) -> bool:
        """Remove a position by plan_id. Returns True if found."""
        if plan_id in self._positions:
            del self._positions[plan_id]
            logger.info("Removed position %s", plan_id)
            return True
        return False

    def snapshot(self) -> PortfolioSnapshot:
        """Aggregate all positions into a portfolio snapshot."""
        net_delta = 0.0
        net_gamma = 0.0
        net_vega = 0.0
        net_theta = 0.0
        total_mv = 0.0
        symbol_mv: dict[str, float] = {}

        for plan_id, legs in self._positions.items():
            for leg in legs:
                net_delta += leg.delta
                net_gamma += leg.gamma
                net_vega += leg.vega
                net_theta += leg.theta
                total_mv += abs(leg.market_value)
                symbol_mv[leg.symbol] = symbol_mv.get(leg.symbol, 0) + abs(leg.market_value)

        # Concentration as % of total
        concentration = {}
        if total_mv > 0:
            for sym, mv in symbol_mv.items():
                concentration[sym] = round(mv / total_mv * 100, 1)

        margin_est = total_mv / self._capital if self._capital > 0 else 0

        return PortfolioSnapshot(
            net_delta=round(net_delta, 2),
            net_gamma=round(net_gamma, 4),
            net_vega=round(net_vega, 2),
            net_theta=round(net_theta, 2),
            total_market_value=round(total_mv, 2),
            position_count=len(self._positions),
            margin_utilization=round(margin_est, 4),
            symbols=list(symbol_mv.keys()),
            concentration=concentration,
        )
