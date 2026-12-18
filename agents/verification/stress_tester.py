"""
Stress Testing Engine.

Runs predefined scenarios against a trade plan to estimate P&L
under adverse conditions.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from agents.verification.pricer import OptionPricer

logger = logging.getLogger(__name__)


@dataclass
class ScenarioResult:
    """P&L result for a single stress scenario."""
    name: str
    description: str
    pnl: float
    pnl_pct: float  # as % of max_loss
    severity: str  # "ok", "warning", "critical"


@dataclass
class StressReport:
    """Full stress test report."""
    scenarios: list[ScenarioResult]
    worst_case_pnl: float
    worst_scenario: str
    passes: bool  # True if no critical scenarios


# Predefined scenario definitions
SCENARIOS = [
    {"name": "spot_up_2sigma",   "desc": "Spot +2σ move",       "spot_mult": 1.04,  "iv_mult": 1.0,  "tte_adj": 0},
    {"name": "spot_down_2sigma", "desc": "Spot −2σ move",       "spot_mult": 0.96,  "iv_mult": 1.0,  "tte_adj": 0},
    {"name": "iv_crush",         "desc": "IV crush −30%",       "spot_mult": 1.0,   "iv_mult": 0.70, "tte_adj": 0},
    {"name": "iv_spike",         "desc": "IV spike +50%",       "spot_mult": 1.0,   "iv_mult": 1.50, "tte_adj": 0},
    {"name": "time_decay_7d",    "desc": "7 days time decay",   "spot_mult": 1.0,   "iv_mult": 1.0,  "tte_adj": -7/365},
    {"name": "crash",            "desc": "Spot −2σ + IV spike", "spot_mult": 0.96,  "iv_mult": 1.50, "tte_adj": 0},
    {"name": "rally_crush",      "desc": "Spot +2σ + IV crush", "spot_mult": 1.04,  "iv_mult": 0.70, "tte_adj": 0},
]


class StressTester:
    """Run scenario-based stress tests on trade plans."""

    def run_scenarios(
        self,
        legs: list[dict[str, Any]],
        spot: float,
        iv: float,
        tte: float,
        r: float = 0.07,
        max_loss: float = 0.0,
    ) -> StressReport:
        """
        Run all predefined stress scenarios.

        Parameters
        ----------
        legs     : List of leg dicts {action, instrument, strike, quantity, iv?}
        spot     : Current spot price
        iv       : Current ATM implied vol
        tte      : Time to expiry in years
        r        : Risk-free rate
        max_loss : Planned max loss (for % calculation)
        """
        if not legs or spot <= 0:
            return StressReport(scenarios=[], worst_case_pnl=0, worst_scenario="N/A", passes=True)

        # Price the current position
        base_legs = [dict(l, iv=l.get("iv", iv)) for l in legs]
        base = OptionPricer.price_spread(base_legs, spot, tte, r, iv)
        base_value = base.net_premium

        results: list[ScenarioResult] = []
        for sc in SCENARIOS:
            stressed_spot = spot * sc["spot_mult"]
            stressed_iv = iv * sc["iv_mult"]
            stressed_tte = max(1 / 365, tte + sc["tte_adj"])

            stressed_legs = [dict(l, iv=stressed_iv) for l in legs]
            stressed = OptionPricer.price_spread(stressed_legs, stressed_spot, stressed_tte, r, stressed_iv)
            pnl = stressed.net_premium - base_value

            pnl_pct = (pnl / abs(max_loss) * 100) if max_loss != 0 else 0

            if pnl_pct < -80:
                severity = "critical"
            elif pnl_pct < -40:
                severity = "warning"
            else:
                severity = "ok"

            results.append(ScenarioResult(
                name=sc["name"],
                description=sc["desc"],
                pnl=round(pnl, 2),
                pnl_pct=round(pnl_pct, 1),
                severity=severity,
            ))

        worst = min(results, key=lambda r: r.pnl)
        passes = not any(r.severity == "critical" for r in results)

        return StressReport(
            scenarios=results,
            worst_case_pnl=worst.pnl,
            worst_scenario=worst.name,
            passes=passes,
        )
