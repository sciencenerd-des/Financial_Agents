"""
SEBI Regulatory Monitor.

Assesses the impact of SEBI circulars on the portfolio by matching
rule categories against open positions.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Rule categories and their matching logic
# ---------------------------------------------------------------------------

RULE_CATEGORIES = {
    "margin_change": {
        "keywords": ["margin", "span", "exposure", "peak margin"],
        "severity_base": "high",
    },
    "lot_size_change": {
        "keywords": ["lot size", "market lot", "contract size"],
        "severity_base": "medium",
    },
    "position_limit": {
        "keywords": ["position limit", "open interest limit", "client level"],
        "severity_base": "high",
    },
    "new_instrument": {
        "keywords": ["new product", "weekly", "monthly", "new expiry"],
        "severity_base": "low",
    },
    "circuit_breaker": {
        "keywords": ["circuit breaker", "price band", "circuit limit", "trading halt"],
        "severity_base": "medium",
    },
    "settlement": {
        "keywords": ["settlement", "t+1", "t+0", "delivery"],
        "severity_base": "medium",
    },
}

SEVERITY_ORDER = {"low": 1, "medium": 2, "high": 3, "critical": 4}


@dataclass
class ImpactItem:
    """A single impact on a position or portfolio."""
    category: str
    severity: str
    affected_symbol: str | None
    description: str
    required_action: str


@dataclass
class ImpactAssessment:
    """Full impact assessment for a regulatory circular."""
    circular_id: str
    categories_matched: list[str]
    overall_severity: str
    impacts: list[ImpactItem] = field(default_factory=list)
    summary: str = ""


class RegulatoryMonitor:
    """Assess impact of SEBI circulars on portfolio positions."""

    def assess_impact(
        self,
        circular: dict[str, Any],
        positions: dict[str, dict[str, Any]] | None = None,
    ) -> ImpactAssessment:
        """
        Assess impact of a SEBI circular.

        Parameters
        ----------
        circular  : {id, title, text, effective_date}
        positions : dict of plan_id → {symbol, strategy, legs}
        """
        circular_id = circular.get("id", "UNK")
        title = circular.get("title", "").lower()
        text = circular.get("text", "").lower()
        full_text = f"{title} {text}"
        positions = positions or {}

        matched_categories: list[str] = []
        impacts: list[ImpactItem] = []

        for cat_name, cat_info in RULE_CATEGORIES.items():
            if any(kw in full_text for kw in cat_info["keywords"]):
                matched_categories.append(cat_name)
                impacts.extend(
                    self._assess_category(cat_name, cat_info, circular, positions)
                )

        # Overall severity = max of matched categories
        if impacts:
            max_sev = max(impacts, key=lambda i: SEVERITY_ORDER.get(i.severity, 0))
            overall = max_sev.severity
        elif matched_categories:
            overall = max(
                matched_categories,
                key=lambda c: SEVERITY_ORDER.get(RULE_CATEGORIES[c]["severity_base"], 0),
            )
            overall = RULE_CATEGORIES[overall]["severity_base"]
        else:
            overall = "low"

        summary = (
            f"Circular {circular_id}: {len(matched_categories)} categories matched, "
            f"{len(impacts)} impacts identified, severity={overall}"
        )

        return ImpactAssessment(
            circular_id=circular_id,
            categories_matched=matched_categories,
            overall_severity=overall,
            impacts=impacts,
            summary=summary,
        )

    def _assess_category(
        self,
        category: str,
        cat_info: dict,
        circular: dict,
        positions: dict[str, dict],
    ) -> list[ImpactItem]:
        """Generate impact items for a matched category."""
        items: list[ImpactItem] = []
        base_severity = cat_info["severity_base"]

        if not positions:
            items.append(ImpactItem(
                category=category,
                severity=base_severity,
                affected_symbol=None,
                description=f"{category.replace('_', ' ').title()} change detected in circular",
                required_action=self._action_for_category(category),
            ))
            return items

        for plan_id, pos in positions.items():
            symbol = pos.get("symbol", "UNKNOWN")
            # Check if this position is affected
            severity = base_severity
            if category == "margin_change":
                severity = "high"
            elif category == "position_limit" and pos.get("quantity", 0) > 100:
                severity = "critical"

            items.append(ImpactItem(
                category=category,
                severity=severity,
                affected_symbol=symbol,
                description=f"{category.replace('_', ' ').title()} may affect {symbol} position ({plan_id})",
                required_action=self._action_for_category(category),
            ))

        return items

    @staticmethod
    def _action_for_category(category: str) -> str:
        actions = {
            "margin_change": "Review margin requirements and adjust position sizes",
            "lot_size_change": "Recalculate position quantities for new lot size",
            "position_limit": "Check current OI against new limits; reduce if necessary",
            "new_instrument": "Evaluate new instruments for strategy opportunities",
            "circuit_breaker": "Review stop-loss levels against new circuit limits",
            "settlement": "Verify settlement obligations and timeline",
        }
        return actions.get(category, "Review circular and assess impact")
