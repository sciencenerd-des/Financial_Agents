from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


TOPICS = {
    "market.regime",
    "market.iv_surface",
    "market.flow",
    "perception.alerts",
    "trade.plan",
    "trade.audit",
    "portfolio.state",
    "portfolio.adjustment",
    "report.narrative",
    "regulatory.alert",
}


class AgentName(str, Enum):
    PERCEPTION = "perception"
    DRAFTING = "drafting"
    VERIFICATION = "verification"
    ORCHESTRATOR = "orchestrator"
    TRANSLATION = "translation"
    GATEWAY = "gateway"


class Priority(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


class AuditDecision(str, Enum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


class WorkflowStatus(str, Enum):
    CREATED = "created"
    PLANNED = "planned"
    AUDITED = "audited"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    BLOCKED = "blocked"
    FAILED = "failed"


class SandboxExecutionStatus(str, Enum):
    SUCCESS = "success"
    FAILED = "failed"
    TIMEOUT = "timeout"


class EventEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source_agent: AgentName
    target_agent: AgentName | Literal["all", "external"] | None = None
    topic: str
    correlation_id: str
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    priority: Priority = Priority.NORMAL
    payload: dict[str, Any]
    schema_version: Literal["v1"] = "v1"

    @field_validator("topic")
    @classmethod
    def validate_topic(cls, value: str) -> str:
        if value not in TOPICS:
            raise ValueError(f"unsupported topic: {value}")
        return value


class MemoryMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent: str
    symbol: str | None = None
    strategy: str | None = None
    timeframe: str | None = None
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    ttl: int = Field(default=86_400, ge=1)


class MemoryRecordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    namespace: str = Field(pattern=r"^mem/[a-z_]+/[A-Za-z0-9._:-]+$")
    content: str
    metadata: MemoryMetadata


class MemorySearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    namespace: str = Field(pattern=r"^mem/[a-z_]+/[A-Za-z0-9._:*-]+$")
    query: str
    limit: int = Field(default=5, ge=1, le=50)


class MemoryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memory_id: str
    namespace: str
    content: str
    score: float | None = None
    metadata: MemoryMetadata


class SandboxResourceLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cpu_count: int = Field(default=1, ge=1)
    memory_mb: int = Field(default=512, ge=128)
    disk_mb: int = Field(default=1024, ge=256)


class SandboxExecutionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str
    code_or_command: str
    language: Literal["python", "bash", "javascript", "sql"] = "python"
    timeout_sec: int = Field(default=60, ge=1, le=1200)
    resource_limits: SandboxResourceLimits = Field(default_factory=SandboxResourceLimits)
    artifacts_expected: list[str] = Field(default_factory=list)


class SandboxExecutionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: SandboxExecutionStatus
    stdout: str = ""
    stderr: str = ""
    artifacts: list[str] = Field(default_factory=list)
    exit_code: int = 0
    runtime_ms: int = 0


class LLMMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[LLMMessage]
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1000, ge=1, le=8192)
    response_schema: dict[str, Any] | None = None
    idempotency_key: str | None = None


class LLMGenerateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: dict[str, Any]
    raw: dict[str, Any]


class TradeLeg(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["buy", "sell"]
    instrument: Literal["call", "put", "future", "spot"]
    strike: float | None = None
    expiry: str | None = None
    quantity: int = Field(ge=1)
    delta: float | None = None


class TradePlanPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    symbol: str
    bias: Literal["bullish", "bearish", "neutral"]
    strategy: str
    time_horizon: str
    risk_budget: float = Field(gt=0)
    entry_conditions: list[str]
    exit_conditions: list[str]
    legs: list[TradeLeg]
    max_loss: float = Field(ge=0)
    expected_return: float
    confidence: float = Field(ge=0, le=1)
    rationale: str


class TradeAuditPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audit_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    plan_id: str
    decision: AuditDecision
    score: float = Field(ge=0, le=1)
    findings: list[str] = Field(default_factory=list)
    remediation: list[str] = Field(default_factory=list)


class PortfolioStatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    portfolio_id: str = "default"
    net_delta: float = 0.0
    net_vega_pct: float = 0.0
    margin_utilization: float = 0.0
    daily_pnl_pct: float = 0.0


class PortfolioAdjustmentPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    status: WorkflowStatus
    adjustment_actions: list[str]
    reason: str


class NarrativePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    narrative_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    audience: Literal["trader", "risk", "stakeholder"]
    summary: str
    details: str
    actions: list[str] = Field(default_factory=list)


class PerceptionEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbols: list[str] = Field(min_length=1)
    timeframe: str = "intraday"
    expiry: str | None = None
    correlation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    features: dict[str, float] = Field(default_factory=dict)


class PerceptionEvaluateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correlation_id: str
    regime_event: EventEnvelope
    iv_event: EventEnvelope
    flow_event: EventEnvelope


class DraftingPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    bias: Literal["bullish", "bearish", "neutral"]
    time_horizon: str
    risk_budget: float = Field(gt=0)
    intent: str
    correlation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    regime_context: dict[str, Any] = Field(default_factory=dict)
    portfolio_state: PortfolioStatePayload | None = None


class DraftingPlanResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correlation_id: str
    event: EventEnvelope
    trade_plan: TradePlanPayload
    reasoning_trace: str | None = None


class VerificationAuditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trade_plan: TradePlanPayload
    correlation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    portfolio_state: PortfolioStatePayload = Field(default_factory=PortfolioStatePayload)


class VerificationAuditResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correlation_id: str
    event: EventEnvelope
    audit: TradeAuditPayload


class OrchestratorDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trade_plan: TradePlanPayload
    audit: TradeAuditPayload
    portfolio_state: PortfolioStatePayload = Field(default_factory=PortfolioStatePayload)
    correlation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    workflow_id: str | None = None


class OrchestratorDecisionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    status: WorkflowStatus
    approval_required: bool
    approval_token: str | None = None
    reason: str


class WorkflowStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correlation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    payload: dict[str, Any] = Field(default_factory=dict)


class WorkflowStartResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    status: WorkflowStatus
    correlation_id: str


class WorkflowApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve: bool
    approval_token: str
    reason: str | None = None


class WorkflowResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    correlation_id: str
    status: WorkflowStatus
    payload: dict[str, Any]
    approval_token: str | None = None
    reason: str | None = None
    created_at: datetime
    updated_at: datetime


class WorkflowListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflows: list[WorkflowResponse]
    total: int
    status_filter: WorkflowStatus | None = None


class TranslationNarrateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audience: Literal["trader", "risk", "stakeholder"]
    correlation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    context: dict[str, Any]


class TranslationNarrateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correlation_id: str
    event: EventEnvelope
    narrative: NarrativePayload


def new_event(
    *,
    source_agent: AgentName,
    target_agent: AgentName | Literal["all", "external"] | None,
    topic: str,
    correlation_id: str,
    payload: dict[str, Any],
    confidence: float = 0.5,
    priority: Priority = Priority.NORMAL,
) -> EventEnvelope:
    return EventEnvelope(
        source_agent=source_agent,
        target_agent=target_agent,
        topic=topic,
        correlation_id=correlation_id,
        payload=payload,
        confidence=confidence,
        priority=priority,
    )
