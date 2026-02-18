from __future__ import annotations

from shared.adapters.base import MemoryStore
from shared.config import Settings
from shared.contracts import (
    AgentName,
    AuditDecision,
    MemoryMetadata,
    MemoryRecordInput,
    Priority,
    TradeAuditPayload,
    VerificationAuditRequest,
    VerificationAuditResponse,
    new_event,
)
from shared.messaging import MessageBus


class VerificationService:
    def __init__(self, memory_store: MemoryStore, bus: MessageBus, settings: Settings) -> None:
        self._memory_store = memory_store
        self._bus = bus
        self._settings = settings

    async def audit(self, request: VerificationAuditRequest) -> VerificationAuditResponse:
        findings: list[str] = []
        remediation: list[str] = []

        plan = request.trade_plan
        plan_delta = sum((leg.delta or 0.0) * leg.quantity for leg in plan.legs)
        projected_delta = request.portfolio_state.net_delta + plan_delta

        if not plan.legs:
            findings.append("Trade plan has no legs")
            remediation.append("Add at least one executable leg")

        if plan.max_loss > plan.risk_budget:
            findings.append("Max loss exceeds risk budget")
            remediation.append("Reduce size or choose lower-risk structure")

        if abs(projected_delta) > self._settings.max_net_delta:
            findings.append("Projected net delta breaches portfolio limit")
            remediation.append("Hedge delta or reduce quantity")

        if request.portfolio_state.margin_utilization > self._settings.max_margin_utilization:
            findings.append("Current margin utilization already above threshold")
            remediation.append("Deleverage before adding position")

        score = 1.0
        score -= 0.25 * len(findings)
        score = max(0.0, min(score, 1.0))

        decision = AuditDecision.PASS
        if findings:
            if any("breaches" in finding or "exceeds" in finding for finding in findings):
                decision = AuditDecision.FAIL
            else:
                decision = AuditDecision.WARN

        audit = TradeAuditPayload(
            plan_id=plan.plan_id,
            decision=decision,
            score=score,
            findings=findings,
            remediation=remediation,
        )

        event = new_event(
            source_agent=AgentName.VERIFICATION,
            target_agent=AgentName.ORCHESTRATOR,
            topic="trade.audit",
            correlation_id=request.correlation_id,
            payload=audit.model_dump(mode="json"),
            confidence=score,
            priority=Priority.CRITICAL if decision == AuditDecision.FAIL else Priority.HIGH,
        )
        await self._bus.publish(event.topic, event)

        await self._memory_store.add(
            MemoryRecordInput(
                namespace=f"mem/verification/{audit.audit_id}",
                content=f"Audit for plan {plan.plan_id}: {decision.value}; findings={findings}",
                metadata=MemoryMetadata(
                    agent=AgentName.VERIFICATION.value,
                    symbol=plan.symbol,
                    strategy=plan.strategy,
                    timeframe=plan.time_horizon,
                    confidence=score,
                    ttl=86_400,
                ),
            )
        )
        await self._memory_store.add(
            MemoryRecordInput(
                namespace=f"mem/shared/{plan.symbol}-audit",
                content=f"Audit decision={decision.value} score={score:.2f}",
                metadata=MemoryMetadata(
                    agent=AgentName.VERIFICATION.value,
                    symbol=plan.symbol,
                    strategy=plan.strategy,
                    timeframe=plan.time_horizon,
                    confidence=score,
                    ttl=43_200,
                ),
            )
        )

        return VerificationAuditResponse(
            correlation_id=request.correlation_id,
            event=event,
            audit=audit,
        )
