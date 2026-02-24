"""
Three-Tier Alert System for the Perception Agent.

Classifies perception outputs into three alert tiers and routes them
to the appropriate delivery channels per the architecture config:

  Tier 1 (Critical) – regime transitions   → push, dashboard, audio
  Tier 2 (Warning)  – IV anomalies (>2σ)   → dashboard
  Tier 3 (Info)     – routine flow/metrics  → morning digest
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import IntEnum
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

class AlertTier(IntEnum):
    TIER1 = 1  # Critical – immediate action
    TIER2 = 2  # Warning  – attention needed
    TIER3 = 3  # Info     – digest / log


# Default delivery channels per tier (from architecture config)
TIER_CHANNELS: dict[AlertTier, list[str]] = {
    AlertTier.TIER1: ["push_notification", "dashboard", "audio"],
    AlertTier.TIER2: ["dashboard"],
    AlertTier.TIER3: ["morning_digest"],
}


@dataclass
class Alert:
    """A single alert emitted by the Perception Agent."""
    tier: AlertTier
    title: str
    message: str
    source: str          # e.g. "regime_classifier", "iv_surface", "flow_detector"
    channels: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


# ---------------------------------------------------------------------------
# Alert Engine
# ---------------------------------------------------------------------------

class AlertEngine:
    """
    Inspects regime predictions, IV anomalies, and flow signals and
    emits appropriately-tiered alerts.
    """

    def __init__(
        self,
        tier1_threshold: float = 0.60,
        tier2_anomaly_std: float = 2.0,
    ):
        self._tier1_threshold = tier1_threshold
        self._tier2_std = tier2_anomaly_std

    # ---- classification ----------------------------------------------------

    def classify_alerts(
        self,
        regime_pred: dict[str, Any] | None = None,
        iv_anomalies: list[dict[str, Any]] | None = None,
        flow_signal: dict[str, Any] | None = None,
    ) -> list[Alert]:
        """
        Analyse the outputs of the three perception modules and return
        a list of alerts, each tagged with the correct tier and channels.
        """
        alerts: list[Alert] = []

        # --- Tier 1: Regime transition alerts --------------------------------
        if regime_pred:
            prob = regime_pred.get("probability", 0.0)
            is_transition = regime_pred.get("is_transition", False)
            regime = regime_pred.get("regime", "Unknown")

            if is_transition and prob >= self._tier1_threshold:
                alert = Alert(
                    tier=AlertTier.TIER1,
                    title="Regime Transition Detected",
                    message=f"Regime → {regime} (probability {prob:.0%})",
                    source="regime_classifier",
                    channels=list(TIER_CHANNELS[AlertTier.TIER1]),
                    metadata={"regime": regime, "probability": prob},
                )
                alerts.append(alert)
                logger.warning("TIER-1 ALERT: %s", alert.message)

        # --- Tier 2: IV surface anomalies -----------------------------------
        if iv_anomalies:
            for anomaly in iv_anomalies:
                z = abs(anomaly.get("z_score", 0.0))
                if z >= self._tier2_std:
                    direction = anomaly.get("direction", "unknown")
                    strike = anomaly.get("strike", 0)
                    alert = Alert(
                        tier=AlertTier.TIER2,
                        title="IV Surface Anomaly",
                        message=f"Strike {strike:.0f} is {z:.1f}σ {direction} vs SABR fit",
                        source="iv_surface",
                        channels=list(TIER_CHANNELS[AlertTier.TIER2]),
                        metadata=anomaly,
                    )
                    alerts.append(alert)
                    logger.info("TIER-2 ALERT: %s", alert.message)

        # --- Tier 3: Flow & routine digest items ----------------------------
        if flow_signal:
            bias = flow_signal.get("bias", "neutral")
            strength = flow_signal.get("strength", 0.0)
            max_pain = flow_signal.get("max_pain", 0)
            pcr = flow_signal.get("pcr_overall", 1.0)

            alert = Alert(
                tier=AlertTier.TIER3,
                title="Flow Digest",
                message=f"Bias={bias} strength={strength:.0%} | MaxPain={max_pain:.0f} | PCR={pcr:.2f}",
                source="flow_detector",
                channels=list(TIER_CHANNELS[AlertTier.TIER3]),
                metadata={
                    "bias": bias,
                    "strength": strength,
                    "max_pain": max_pain,
                    "pcr": pcr,
                },
            )
            alerts.append(alert)

        return alerts

    # ---- routing helper ----------------------------------------------------

    @staticmethod
    def route(alert: Alert) -> list[str]:
        """Return the delivery channels for an alert (already set during classify)."""
        return alert.channels

    # ---- payload helper ----------------------------------------------------

    @staticmethod
    def alerts_to_payload(alerts: list[Alert]) -> dict[str, Any]:
        """Pack alerts into a message bus payload."""
        return {
            "alert_count": len(alerts),
            "has_critical": any(a.tier == AlertTier.TIER1 for a in alerts),
            "alerts": [
                {
                    "tier": int(a.tier),
                    "title": a.title,
                    "message": a.message,
                    "source": a.source,
                    "channels": a.channels,
                    "metadata": a.metadata,
                    "timestamp": a.timestamp,
                }
                for a in alerts
            ],
        }
