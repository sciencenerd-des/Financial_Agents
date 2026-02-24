"""
Seven-Dimension Audit Pipeline.

Expands the verification audit from 5 basic checks to 7 full dimensions:
1. Pricing   2. Greeks   3. Risk/Reward   4. Liquidity
5. Strategy Coherence   6. Portfolio Fit   7. Timing
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from agents.verification.pricer import OptionPricer

logger = logging.getLogger(__name__)


@dataclass
class DimensionResult:
    """Result of a single audit dimension."""
    dimension: str
    passed: bool
    score: float  # 0.0 to 1.0
    findings: list[str] = field(default_factory=list)
    remediation: list[str] = field(default_factory=list)


@dataclass
class AuditResult:
    """Full audit result across all 7 dimensions."""
    overall_score: float
    decision: str  # "pass", "warn", "fail"
    dimensions: list[DimensionResult] = field(default_factory=list)
    findings: list[str] = field(default_factory=list)
    remediation: list[str] = field(default_factory=list)


class AuditPipeline:
    """Seven-dimension audit pipeline for trade plans."""

    def __init__(
        self,
        max_net_delta: float = 500,
        max_vega_pct: float = 2.0,
        min_rr_ratio: float = 1.5,
        max_margin_util: float = 0.80,
        min_oi: float = 500,
        min_days_to_expiry: int = 2,
    ):
        self._max_delta = max_net_delta
        self._max_vega_pct = max_vega_pct
        self._min_rr = min_rr_ratio
        self._max_margin = max_margin_util
        self._min_oi = min_oi
        self._min_dte = min_days_to_expiry
        self._pricer = OptionPricer()

    def run_audit(
        self,
        plan: dict[str, Any],
        portfolio: dict[str, Any] | None = None,
        market: dict[str, Any] | None = None,
    ) -> AuditResult:
        """
        Run all 7 audit dimensions against a trade plan.

        Parameters
        ----------
        plan      : Trade plan dict with keys: legs, risk_budget, max_loss, strategy, etc.
        portfolio : Current portfolio state (net_delta, margin_utilization, etc.)
        market    : Market context (spot, iv, tte, oi per strike, etc.)
        """
        portfolio = portfolio or {}
        market = market or {}

        dims = [
            self._check_pricing(plan, market),
            self._check_greeks(plan, portfolio),
            self._check_risk_reward(plan),
            self._check_liquidity(plan, market),
            self._check_strategy_coherence(plan),
            self._check_portfolio_fit(plan, portfolio),
            self._check_timing(plan, market),
        ]

        all_findings = []
        all_remediation = []
        scores = []
        for d in dims:
            all_findings.extend(d.findings)
            all_remediation.extend(d.remediation)
            scores.append(d.score)

        overall = sum(scores) / len(scores) if scores else 0.0

        # Hard fail if any dimension has a critical (zero) score
        has_critical_failure = any(s == 0.0 for s in scores)

        if has_critical_failure or overall < 0.5:
            decision = "fail"
        elif overall >= 0.85:
            decision = "pass"
        else:
            decision = "warn"

        return AuditResult(
            overall_score=round(overall, 3),
            decision=decision,
            dimensions=dims,
            findings=all_findings,
            remediation=all_remediation,
        )

    # ---- Dimension 1: Pricing ----------------------------------------------

    def _check_pricing(self, plan: dict, market: dict) -> DimensionResult:
        findings, remediation = [], []
        spot = market.get("spot", 0)
        tte = market.get("tte", 7 / 365)
        r = market.get("risk_free_rate", 0.07)
        default_iv = market.get("iv", 0.20)

        legs = plan.get("legs", [])
        if not legs or spot <= 0:
            return DimensionResult("pricing", True, 1.0)

        try:
            spread = OptionPricer.price_spread(legs, spot, tte, r, default_iv)
            plan_max_loss = plan.get("max_loss", 0)
            if plan_max_loss > 0 and abs(spread.max_loss) > 0:
                deviation = abs(abs(spread.max_loss) - plan_max_loss) / plan_max_loss
                if deviation > 0.20:
                    findings.append(f"Priced max loss deviates {deviation:.0%} from plan")
                    remediation.append("Review leg pricing assumptions")
        except Exception as e:
            findings.append(f"Pricing error: {e}")

        score = 1.0 - 0.5 * len(findings)
        return DimensionResult("pricing", not findings, max(0, score), findings, remediation)

    # ---- Dimension 2: Greeks -----------------------------------------------

    def _check_greeks(self, plan: dict, portfolio: dict) -> DimensionResult:
        findings, remediation = [], []
        legs = plan.get("legs", [])

        plan_delta = sum((l.get("delta", 0) or 0) * l.get("quantity", 0) for l in legs)
        net_delta = portfolio.get("net_delta", 0) + plan_delta

        if abs(net_delta) > self._max_delta:
            findings.append(f"Projected net delta {net_delta:.0f} exceeds limit {self._max_delta}")
            remediation.append("Hedge delta or reduce quantity")

        score = 1.0 if not findings else 0.3
        return DimensionResult("greeks", not findings, score, findings, remediation)

    # ---- Dimension 3: Risk/Reward ------------------------------------------

    def _check_risk_reward(self, plan: dict) -> DimensionResult:
        findings, remediation = [], []
        max_loss = plan.get("max_loss", 0)
        budget = plan.get("risk_budget", 0)
        expected_return = plan.get("expected_return", 0)

        if max_loss > budget:
            findings.append(f"Max loss {max_loss} exceeds risk budget {budget}")
            remediation.append("Reduce position size or choose tighter spread")

        if max_loss > 0 and expected_return > 0:
            rr = expected_return / max_loss
            if rr < self._min_rr:
                findings.append(f"R:R ratio {rr:.2f} below minimum {self._min_rr}")
                remediation.append("Widen spread or improve entry for better R:R")

        # Budget breach is a hard fail
        if max_loss > budget and budget > 0:
            score = 0.0
        else:
            score = 1.0 - 0.35 * len(findings)
        return DimensionResult("risk_reward", not findings, max(0, score), findings, remediation)

    # ---- Dimension 4: Liquidity --------------------------------------------

    def _check_liquidity(self, plan: dict, market: dict) -> DimensionResult:
        findings, remediation = [], []
        legs = plan.get("legs", [])
        oi_map = market.get("oi_by_strike", {})

        for leg in legs:
            strike = leg.get("strike", 0)
            oi = oi_map.get(str(int(strike)), self._min_oi + 1)
            if oi < self._min_oi:
                findings.append(f"Strike {strike} OI={oi} below minimum {self._min_oi}")
                remediation.append(f"Move to more liquid strike near {strike}")

        score = 1.0 if not findings else 0.5
        return DimensionResult("liquidity", not findings, score, findings, remediation)

    # ---- Dimension 5: Strategy Coherence -----------------------------------

    def _check_strategy_coherence(self, plan: dict) -> DimensionResult:
        findings, remediation = [], []
        legs = plan.get("legs", [])
        strategy = plan.get("strategy", "")
        bias = plan.get("bias", "")

        if not legs:
            findings.append("Plan has no legs")
            remediation.append("Add at least one executable leg")
        else:
            for leg in legs:
                if not leg.get("strike") or leg["strike"] <= 0:
                    findings.append(f"Invalid strike: {leg.get('strike')}")
                    remediation.append("Use valid positive strike price")

            # Check bias/instrument consistency
            instruments = [l.get("instrument") for l in legs]
            if bias == "bullish" and all(i == "put" for i in instruments):
                findings.append("Bullish bias but all legs are puts")
                remediation.append("Review strategy selection")
            elif bias == "bearish" and all(i == "call" for i in instruments):
                findings.append("Bearish bias but all legs are calls")
                remediation.append("Review strategy selection")

        score = 1.0 - 0.3 * len(findings)
        return DimensionResult("strategy_coherence", not findings, max(0, score), findings, remediation)

    # ---- Dimension 6: Portfolio Fit ----------------------------------------

    def _check_portfolio_fit(self, plan: dict, portfolio: dict) -> DimensionResult:
        findings, remediation = [], []
        margin = portfolio.get("margin_utilization", 0)

        if margin > self._max_margin:
            findings.append(f"Margin utilization {margin:.0%} exceeds {self._max_margin:.0%}")
            remediation.append("Deleverage before adding position")

        score = 1.0 if not findings else 0.2
        return DimensionResult("portfolio_fit", not findings, score, findings, remediation)

    # ---- Dimension 7: Timing -----------------------------------------------

    def _check_timing(self, plan: dict, market: dict) -> DimensionResult:
        findings, remediation = [], []
        tte_days = market.get("tte", 7 / 365) * 365

        if tte_days < self._min_dte:
            findings.append(f"Only {tte_days:.1f} days to expiry (min={self._min_dte})")
            remediation.append("Use next expiry to avoid gamma risk")

        score = 1.0 if not findings else 0.4
        return DimensionResult("timing", not findings, score, findings, remediation)
