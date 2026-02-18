from __future__ import annotations

from fastapi import APIRouter, FastAPI, HTTPException

from agents.orchestrator.service import OrchestratorService
from shared.config import get_settings
from shared.contracts import (
    OrchestratorDecisionRequest,
    OrchestratorDecisionResponse,
    WorkflowApproveRequest,
    WorkflowListResponse,
    WorkflowResponse,
    WorkflowStartRequest,
    WorkflowStartResponse,
    WorkflowStatus,
)
from shared.errors import WorkflowApprovalError, WorkflowNotFoundError
from shared.runtime import get_bus, get_workflow_repository

router = APIRouter()
service = OrchestratorService(get_workflow_repository(), get_bus(), get_settings())


@router.post("/v1/agents/orchestrator/decide", response_model=OrchestratorDecisionResponse)
async def decide(request: OrchestratorDecisionRequest) -> OrchestratorDecisionResponse:
    try:
        return await service.decide(request)
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/v1/workflows/start", response_model=WorkflowStartResponse)
async def start_workflow(request: WorkflowStartRequest) -> WorkflowStartResponse:
    try:
        return await service.start_workflow(request)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/v1/workflows/{workflow_id}/approve", response_model=WorkflowResponse)
async def approve_workflow(workflow_id: str, request: WorkflowApproveRequest) -> WorkflowResponse:
    try:
        return await service.approve(workflow_id, request)
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WorkflowApprovalError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/v1/workflows/{workflow_id}", response_model=WorkflowResponse)
async def get_workflow(workflow_id: str) -> WorkflowResponse:
    try:
        return await service.get_workflow(workflow_id)
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/v1/workflows", response_model=WorkflowListResponse)
async def list_workflows(
    status: WorkflowStatus | None = None,
    limit: int = 50,
) -> WorkflowListResponse:
    try:
        workflows = await service.list_workflows(status=status, limit=limit)
        return WorkflowListResponse(
            workflows=workflows,
            total=len(workflows),
            status_filter=status,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def create_app() -> FastAPI:
    app = FastAPI(title="Orchestrator Agent", version="v1")
    app.include_router(router)

    @app.on_event("startup")
    async def startup() -> None:
        await service.init()

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "service": "orchestrator"}

    return app


app = create_app()
