"""
Five Invariant Checker.

Enforces portfolio-level risk invariants. Any violation blocks new trades.

Invariants:
  1. Net delta ≤ cap
  2. Net vega %   ≤ cap
  3. Margin utilization ≤ cap
  4. Single-name concentration ≤ cap
  5. Daily P&L drawdown ≤ cap
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class Violation:
    """A single invariant violation."""
    invariant: str
    current_value: float
    limit: float
    message: str


@dataclass
class InvariantResult:
    """Result of invariant checking."""
    passed: bool
    violations: list[Violation] = field(default_factory=list)


class InvariantChecker:
    """Enforce five portfolio invariants."""

    def __init__(
        self,
        max_net_delta: float = 500,
        max_vega_pct: float = 2.0,
        max_margin_util: float = 0.80,
        max_concentration_pct: float = 40.0,
        max_daily_drawdown_pct: float = 3.0,
    ):
        self._max_delta = max_net_delta
        self._max_vega_pct = max_vega_pct
        self._max_margin = max_margin_util
        self._max_conc = max_concentration_pct
        self._max_dd = max_daily_drawdown_pct

    def check(self, snapshot: dict[str, Any]) -> InvariantResult:
        """
        Check all five invariants against a portfolio snapshot.

        snapshot keys: net_delta, net_vega, margin_utilization,
                       concentration (dict symbol→%), daily_pnl (as % of capital)
        """
        violations: list[Violation] = []

        # 1. Net delta
        net_delta = abs(snapshot.get("net_delta", 0))
        if net_delta > self._max_delta:
            violations.append(Violation(
                invariant="net_delta",
                current_value=net_delta,
                limit=self._max_delta,
                message=f"Net delta |{net_delta:.0f}| exceeds limit {self._max_delta}",
            ))

        # 2. Net vega %
        net_vega_pct = abs(snapshot.get("net_vega", 0))
        if net_vega_pct > self._max_vega_pct:
            violations.append(Violation(
                invariant="net_vega",
                current_value=net_vega_pct,
                limit=self._max_vega_pct,
                message=f"Net vega {net_vega_pct:.2f}% exceeds limit {self._max_vega_pct}%",
            ))

        # 3. Margin utilization
        margin = snapshot.get("margin_utilization", 0)
        if margin > self._max_margin:
            violations.append(Violation(
                invariant="margin_utilization",
                current_value=margin,
                limit=self._max_margin,
                message=f"Margin utilization {margin:.0%} exceeds limit {self._max_margin:.0%}",
            ))

        # 4. Single-name concentration
        concentration = snapshot.get("concentration", {})
        for symbol, pct in concentration.items():
            if pct > self._max_conc:
                violations.append(Violation(
                    invariant="concentration",
                    current_value=pct,
                    limit=self._max_conc,
                    message=f"{symbol} concentration {pct:.1f}% exceeds limit {self._max_conc}%",
                ))

        # 5. Daily P&L drawdown
        daily_pnl = snapshot.get("daily_pnl", 0)
        if daily_pnl < -self._max_dd:
            violations.append(Violation(
                invariant="daily_drawdown",
                current_value=daily_pnl,
                limit=-self._max_dd,
                message=f"Daily P&L {daily_pnl:.1f}% exceeds max drawdown {self._max_dd}%",
            ))

        return InvariantResult(
            passed=len(violations) == 0,
            violations=violations,
        )
