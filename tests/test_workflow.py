from __future__ import annotations

import pytest

from agents.drafting.service import DraftingService
from agents.orchestrator.service import OrchestratorService
from agents.perception.service import PerceptionService
from agents.translation.service import TranslationService
from agents.verification.service import VerificationService
from shared.adapters.in_memory import InMemoryMemoryStore, MockLLMClient, MockMarketDataProvider
from shared.config import Settings
from shared.contracts import (
    DraftingPlanRequest,
    OrchestratorDecisionRequest,
    PerceptionEvaluateRequest,
    TranslationNarrateRequest,
    VerificationAuditRequest,
    WorkflowApproveRequest,
    WorkflowStartRequest,
)
from shared.messaging import InMemoryBus
from workflows.repository import InMemoryWorkflowRepository


@pytest.mark.asyncio
async def test_end_to_end_happy_path_requires_approval() -> None:
    bus = InMemoryBus()
    memory = InMemoryMemoryStore()
    llm = MockLLMClient()

    perception = PerceptionService(MockMarketDataProvider(), memory, bus)
    drafting = DraftingService(llm, memory, bus)
    verification = VerificationService(memory, bus, Settings())
    orchestrator = OrchestratorService(InMemoryWorkflowRepository(), bus, Settings())
    translation = TranslationService(llm, memory, bus)

    await orchestrator.init()

    perception_result = await perception.evaluate(
        PerceptionEvaluateRequest(
            symbols=["NIFTY"],
            timeframe="intraday",
            features={"realized_vol": 0.22, "iv_percentile": 0.62, "pcr": 1.01},
        )
    )

    plan_result = await drafting.plan(
        DraftingPlanRequest(
            symbol="NIFTY",
            bias="bullish",
            time_horizon="intraday",
            risk_budget=10000,
            intent="Breakout continuation",
            regime_context=perception_result.regime_event.payload,
        )
    )

    audit_result = await verification.audit(
        VerificationAuditRequest(trade_plan=plan_result.trade_plan)
    )

    workflow = await orchestrator.start_workflow(WorkflowStartRequest(payload={"source": "test"}))
    decision = await orchestrator.decide(
        OrchestratorDecisionRequest(
            workflow_id=workflow.workflow_id,
            trade_plan=plan_result.trade_plan,
            audit=audit_result.audit,
        )
    )

    assert decision.approval_required is True
    assert decision.approval_token

    approved = await orchestrator.approve(
        decision.workflow_id,
        WorkflowApproveRequest(approve=True, approval_token=decision.approval_token),
    )
    assert approved.status.value == "approved"

    narrative = await translation.narrate(
        TranslationNarrateRequest(
            audience="risk",
            context={
                "workflow": approved.model_dump(mode="json"),
                "plan": plan_result.trade_plan.model_dump(mode="json"),
                "audit": audit_result.audit.model_dump(mode="json"),
            },
        )
    )
    assert narrative.narrative.summary


@pytest.mark.asyncio
async def test_verification_fail_blocks_orchestrator() -> None:
    bus = InMemoryBus()
    memory = InMemoryMemoryStore()
    llm = MockLLMClient()
    settings = Settings(max_net_delta=10)

    drafting = DraftingService(llm, memory, bus)
    verification = VerificationService(memory, bus, settings)
    orchestrator = OrchestratorService(InMemoryWorkflowRepository(), bus, settings)
    await orchestrator.init()

    plan = await drafting.plan(
        DraftingPlanRequest(
            symbol="NIFTY",
            bias="bullish",
            time_horizon="intraday",
            risk_budget=100,
            intent="tiny budget",
        )
    )

    manipulated = plan.trade_plan.model_copy(update={"max_loss": 200})
    audit = await verification.audit(VerificationAuditRequest(trade_plan=manipulated))

    decision = await orchestrator.decide(
        OrchestratorDecisionRequest(
            trade_plan=manipulated,
            audit=audit.audit,
        )
    )
    assert decision.status.value == "blocked"
