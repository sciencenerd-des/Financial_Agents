"""
Multichannel Delivery Router.

Routes narratives to appropriate delivery channels (dashboard, email,
push, PDF) based on priority and audience.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


CHANNEL_CONFIG = {
    "dashboard": {"supports_all": True, "priority_min": "low"},
    "push": {"supports_all": True, "priority_min": "normal"},
    "email": {"supports_all": True, "priority_min": "normal"},
    "pdf": {"supports_all": False, "audiences": ["executive", "risk_manager"], "priority_min": "low"},
}

PRIORITY_ORDER = {"low": 1, "normal": 2, "high": 3, "critical": 4}

# Default channel routing per audience
AUDIENCE_CHANNELS = {
    "trader": ["dashboard", "push"],
    "risk_manager": ["dashboard", "email", "pdf"],
    "executive": ["email", "pdf"],
}


@dataclass
class DeliveryAction:
    """A single delivery action for a channel."""
    channel: str
    audience: str
    priority: str
    payload: dict[str, Any]
    status: str = "pending"


@dataclass
class DeliveryPlan:
    """Full delivery plan for a narrative."""
    actions: list[DeliveryAction] = field(default_factory=list)
    channel_count: int = 0


class DeliveryRouter:
    """Route narratives to appropriate delivery channels."""

    def route(
        self,
        narrative: dict[str, Any],
        priority: str = "normal",
        audience: str = "trader",
    ) -> DeliveryPlan:
        """
        Route a narrative to delivery channels.

        Parameters
        ----------
        narrative : {title, summary, body, actions, audience}
        priority  : "low", "normal", "high", "critical"
        audience  : Target audience
        """
        channels = self._resolve_channels(audience, priority)
        actions: list[DeliveryAction] = []

        for channel in channels:
            payload = self._format_for_channel(channel, narrative, audience)
            actions.append(DeliveryAction(
                channel=channel,
                audience=audience,
                priority=priority,
                payload=payload,
            ))

        logger.info("Delivery plan: %d channels for %s (priority=%s)", len(actions), audience, priority)

        return DeliveryPlan(
            actions=actions,
            channel_count=len(actions),
        )

    def _resolve_channels(self, audience: str, priority: str) -> list[str]:
        """Determine which channels to use."""
        base_channels = AUDIENCE_CHANNELS.get(audience, ["dashboard"])
        pri_level = PRIORITY_ORDER.get(priority, 2)

        # Critical priority → add all channels
        if pri_level >= PRIORITY_ORDER["critical"]:
            base_channels = list(set(base_channels + ["push", "email", "dashboard"]))

        # High priority → ensure push
        if pri_level >= PRIORITY_ORDER["high"] and "push" not in base_channels:
            base_channels.append("push")

        # Filter channels that support this audience
        valid = []
        for ch in base_channels:
            config = CHANNEL_CONFIG.get(ch, {})
            if config.get("supports_all"):
                valid.append(ch)
            elif audience in config.get("audiences", []):
                valid.append(ch)

        return valid

    @staticmethod
    def _format_for_channel(channel: str, narrative: dict, audience: str) -> dict[str, Any]:
        """Format narrative payload for a specific channel."""
        title = narrative.get("title", "Update")
        summary = narrative.get("summary", "")
        body = narrative.get("body", "")
        actions = narrative.get("actions", [])

        if channel == "push":
            return {
                "title": title[:60],
                "body": summary[:120],
                "click_action": "open_dashboard",
            }
        elif channel == "email":
            return {
                "subject": title,
                "html_body": f"<h2>{title}</h2><p>{summary}</p><pre>{body}</pre>",
                "recipient_group": audience,
            }
        elif channel == "pdf":
            return {
                "document_title": title,
                "sections": [
                    {"heading": "Summary", "content": summary},
                    {"heading": "Details", "content": body},
                    {"heading": "Recommended Actions", "content": "\n".join(f"• {a}" for a in actions)},
                ],
            }
        else:  # dashboard
            return {
                "widget_type": "narrative_card",
                "title": title,
                "summary": summary,
                "body": body,
                "actions": actions,
            }
