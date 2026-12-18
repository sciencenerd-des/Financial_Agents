"""
Cross-Agent Event Router.

Wires the 5-agent pipeline together by subscribing to message bus topics
and routing events to the appropriate agent services.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger(__name__)


@dataclass
class RouteRecord:
    """Record of an event being routed."""
    source_topic: str
    target: str
    action: str
    payload_summary: str


class EventRouter:
    """
    Central event router that connects agent outputs to inputs.

    Routes:
      perception.alerts  → Drafting (Tier-1 alerts trigger trade plans)
      market.regime      → Orchestrator (regime change → adjustment protocol)
      trade.plan         → Verification (audit before execution)
      trade.audit        → Orchestrator (decide approval / rejection)
      report.narrative   → Translation delivery
      regulatory.alert   → All agents (parameter updates)
    """

    def __init__(self) -> None:
        self._handlers: dict[str, list[Callable]] = {}
        self._route_log: list[RouteRecord] = []

    def register(self, topic: str, handler: Callable) -> None:
        """Register a handler for a topic."""
        if topic not in self._handlers:
            self._handlers[topic] = []
        self._handlers[topic].append(handler)
        logger.info("Registered handler for topic: %s", topic)

    async def route_event(self, topic: str, event: dict[str, Any]) -> list[Any]:
        """Route an event to all registered handlers for the topic."""
        handlers = self._handlers.get(topic, [])
        if not handlers:
            logger.warning("No handlers for topic: %s", topic)
            return []

        results = []
        for handler in handlers:
            try:
                result = await handler(event)
                results.append(result)
                self._route_log.append(RouteRecord(
                    source_topic=topic,
                    target=handler.__qualname__,
                    action="routed",
                    payload_summary=str(event.get("message_type", "unknown"))[:50],
                ))
            except Exception as e:
                logger.error("Handler error for %s: %s", topic, e)
                self._route_log.append(RouteRecord(
                    source_topic=topic,
                    target=handler.__qualname__,
                    action=f"error: {e}",
                    payload_summary=str(event.get("message_type", "unknown"))[:50],
                ))

        return results

    @property
    def route_log(self) -> list[RouteRecord]:
        return list(self._route_log)

    @property
    def registered_topics(self) -> list[str]:
        return list(self._handlers.keys())

    def setup_default_routes(
        self,
        on_alert: Callable | None = None,
        on_regime_change: Callable | None = None,
        on_trade_plan: Callable | None = None,
        on_audit_result: Callable | None = None,
        on_regulatory: Callable | None = None,
    ) -> None:
        """Convenience method to wire the standard agent pipeline."""
        if on_alert:
            self.register("perception.alerts", on_alert)
        if on_regime_change:
            self.register("market.regime", on_regime_change)
        if on_trade_plan:
            self.register("trade.plan", on_trade_plan)
        if on_audit_result:
            self.register("trade.audit", on_audit_result)
        if on_regulatory:
            self.register("regulatory.alert", on_regulatory)
