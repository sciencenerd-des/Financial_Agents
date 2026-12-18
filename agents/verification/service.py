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
from agents.verification.audit_pipeline import AuditPipeline
from agents.verification.stress_tester import StressTester


class VerificationService:
    def __init__(self, memory_store: MemoryStore, bus: MessageBus, settings: Settings) -> None:
        self._memory_store = memory_store
        self._bus = bus
        self._settings = settings
        self._audit_pipeline = AuditPipeline(
            max_net_delta=settings.max_net_delta,
            max_margin_util=settings.max_margin_utilization,
        )
        self._stress_tester = StressTester()

    async def audit(self, request: VerificationAuditRequest) -> VerificationAuditResponse:
        plan = request.trade_plan
        plan_dict = plan.model_dump(mode="json")
        portfolio_dict = {
            "net_delta": request.portfolio_state.net_delta,
            "margin_utilization": request.portfolio_state.margin_utilization,
        }
        audit_result = self._audit_pipeline.run_audit(plan_dict, portfolio_dict)
        findings = audit_result.findings
        remediation = audit_result.remediation
        score = audit_result.overall_score

        # --- Stress Testing ---
        legs_raw = plan_dict.get("legs", [])
        stress_report = self._stress_tester.run_scenarios(
            legs=legs_raw,
            spot=22000,  # would come from market data in production
            iv=0.18,
            tte=7 / 365,
            max_loss=plan.max_loss,
        )
        if not stress_report.passes:
            findings.append(f"Stress test critical: {stress_report.worst_scenario} PnL={stress_report.worst_case_pnl:.0f}")
            remediation.append("Review position under adverse scenarios")
            score = max(0, score - 0.15)

        # --- Decision ---
        decision_map = {"pass": AuditDecision.PASS, "warn": AuditDecision.WARN, "fail": AuditDecision.FAIL}
        decision = decision_map.get(audit_result.decision, AuditDecision.WARN)
        if findings and decision == AuditDecision.PASS:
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
