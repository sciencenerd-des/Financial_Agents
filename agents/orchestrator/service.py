from __future__ import annotations

import uuid

from shared.config import Settings
from shared.contracts import (
    AgentName,
    AuditDecision,
    OrchestratorDecisionRequest,
    OrchestratorDecisionResponse,
    PortfolioAdjustmentPayload,
    Priority,
    WorkflowApproveRequest,
    WorkflowResponse,
    WorkflowStartRequest,
    WorkflowStartResponse,
    WorkflowStatus,
    new_event,
)
from shared.errors import WorkflowApprovalError
from shared.messaging import MessageBus
from workflows.repository import InMemoryWorkflowRepository, SQLWorkflowRepository, WorkflowEntity


class OrchestratorService:
    def __init__(
        self,
        repository: InMemoryWorkflowRepository | SQLWorkflowRepository,
        bus: MessageBus,
        settings: Settings,
    ) -> None:
        self._repo = repository
        self._bus = bus
        self._settings = settings

    async def init(self) -> None:
        await self._repo.init()

    async def start_workflow(self, request: WorkflowStartRequest) -> WorkflowStartResponse:
        entity = await self._repo.create(correlation_id=request.correlation_id, payload=request.payload)
        return WorkflowStartResponse(
            workflow_id=entity.workflow_id,
            status=entity.status,
            correlation_id=entity.correlation_id,
        )

    async def decide(self, request: OrchestratorDecisionRequest) -> OrchestratorDecisionResponse:
        workflow = await self._ensure_workflow(request)

        plan_delta = sum((leg.delta or 0.0) * leg.quantity for leg in request.trade_plan.legs)
        projected_delta = request.portfolio_state.net_delta + plan_delta

        approval_required = False
        approval_token: str | None = None
        status = WorkflowStatus.BLOCKED
        reason = "Blocked by risk controls"

        if request.audit.decision == AuditDecision.FAIL:
            status = WorkflowStatus.BLOCKED
            reason = "Verification failed"
        elif abs(projected_delta) > self._settings.max_net_delta:
            status = WorkflowStatus.BLOCKED
            reason = "Projected net delta breach"
        elif request.portfolio_state.net_vega_pct > self._settings.max_net_vega_pct:
            status = WorkflowStatus.BLOCKED
            reason = "Portfolio vega already above max"
        elif request.portfolio_state.margin_utilization > self._settings.max_margin_utilization:
            status = WorkflowStatus.BLOCKED
            reason = "Margin utilization above limit"
        else:
            status = WorkflowStatus.AWAITING_APPROVAL
            reason = "Awaiting explicit human approval"
            approval_required = True
            approval_token = str(uuid.uuid4())

        payload = {
            "trade_plan": request.trade_plan.model_dump(mode="json"),
            "audit": request.audit.model_dump(mode="json"),
            "portfolio_state": request.portfolio_state.model_dump(mode="json"),
        }
        updated = await self._repo.update(
            workflow.workflow_id,
            status=status,
            payload=payload,
            approval_token=approval_token,
            reason=reason,
        )

        adjustment = PortfolioAdjustmentPayload(
            workflow_id=updated.workflow_id,
            status=updated.status,
            adjustment_actions=[
                "reject" if status == WorkflowStatus.BLOCKED else "wait_for_human_approval"
            ],
            reason=reason,
        )

        event = new_event(
            source_agent=AgentName.ORCHESTRATOR,
            target_agent=AgentName.DRAFTING if status == WorkflowStatus.BLOCKED else "external",
            topic="portfolio.adjustment",
            correlation_id=request.correlation_id,
            payload=adjustment.model_dump(mode="json"),
            confidence=0.9 if status != WorkflowStatus.BLOCKED else 0.99,
            priority=Priority.CRITICAL if status == WorkflowStatus.BLOCKED else Priority.HIGH,
        )
        await self._bus.publish(event.topic, event)

        return OrchestratorDecisionResponse(
            workflow_id=updated.workflow_id,
            status=updated.status,
            approval_required=approval_required,
            approval_token=approval_token,
            reason=reason,
        )

    async def approve(self, workflow_id: str, request: WorkflowApproveRequest) -> WorkflowResponse:
        workflow = await self._repo.get(workflow_id)
        if workflow.status != WorkflowStatus.AWAITING_APPROVAL:
            raise WorkflowApprovalError(f"workflow state is {workflow.status}, not awaiting approval")

        if workflow.approval_token != request.approval_token:
            raise WorkflowApprovalError("approval token mismatch")

        status = WorkflowStatus.APPROVED if request.approve else WorkflowStatus.REJECTED
        reason = request.reason or ("Approved by operator" if request.approve else "Rejected by operator")

        updated = await self._repo.update(
            workflow_id,
            status=status,
            payload=workflow.payload,
            approval_token=None,
            reason=reason,
        )

        event = new_event(
            source_agent=AgentName.ORCHESTRATOR,
            target_agent="all",
            topic="portfolio.state",
            correlation_id=workflow.correlation_id,
            payload={
                "workflow_id": workflow_id,
                "status": status.value,
                "reason": reason,
            },
            confidence=1.0,
            priority=Priority.HIGH,
        )
        await self._bus.publish(event.topic, event)

        return updated.to_response()

    async def get_workflow(self, workflow_id: str) -> WorkflowResponse:
        workflow = await self._repo.get(workflow_id)
        return workflow.to_response()

    async def list_workflows(
        self,
        status: WorkflowStatus | None = None,
        limit: int = 50,
    ) -> list[WorkflowResponse]:
        workflows = await self._repo.list(status=status, limit=limit)
        return [w.to_response() for w in workflows]

    async def _ensure_workflow(self, request: OrchestratorDecisionRequest) -> WorkflowEntity:
        if request.workflow_id:
            return await self._repo.get(request.workflow_id)
        return await self._repo.create(
            correlation_id=request.correlation_id,
            payload={"origin": "orchestrator_decide"},
        )
