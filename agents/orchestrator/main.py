from __future__ import annotations

import os
from fastapi import APIRouter, FastAPI, HTTPException, Security, Depends, Request
from fastapi.security import APIKeyHeader
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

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

# Rate limiting setup
limiter = Limiter(key_func=get_remote_address)

# API Key authentication setup
API_KEY = os.getenv('API_KEY')
api_key_header = APIKeyHeader(name='X-API-Key', auto_error=False)

def verify_api_key(api_key: str = Security(api_key_header)):
    """Verify the API key from X-API-Key header."""
    app_env = os.getenv("APP_ENV", "dev").lower()
    if not API_KEY and app_env in {"dev", "test"}:
        return "dev-bypass"

    if not API_KEY:
        raise HTTPException(status_code=500, detail='API_KEY not configured on server')
    if api_key != API_KEY:
        raise HTTPException(status_code=401, detail='Invalid or missing API key')
    return api_key


@router.post("/v1/agents/orchestrator/decide", response_model=OrchestratorDecisionResponse)
@limiter.limit("100/minute")
async def decide(request: Request, body: OrchestratorDecisionRequest, api_key: str = Depends(verify_api_key)) -> OrchestratorDecisionResponse:
    try:
        return await service.decide(body)
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/v1/workflows/start", response_model=WorkflowStartResponse)
@limiter.limit("100/minute")
async def start_workflow(request: Request, body: WorkflowStartRequest, api_key: str = Depends(verify_api_key)) -> WorkflowStartResponse:
    try:
        return await service.start_workflow(body)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/v1/workflows/{workflow_id}/approve", response_model=WorkflowResponse)
@limiter.limit("100/minute")
async def approve_workflow(request: Request, workflow_id: str, body: WorkflowApproveRequest, api_key: str = Depends(verify_api_key)) -> WorkflowResponse:
    try:
        return await service.approve(workflow_id, body)
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WorkflowApprovalError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/v1/workflows/{workflow_id}", response_model=WorkflowResponse)
@limiter.limit("100/minute")
async def get_workflow(request: Request, workflow_id: str, api_key: str = Depends(verify_api_key)) -> WorkflowResponse:
    try:
        return await service.get_workflow(workflow_id)
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/v1/workflows", response_model=WorkflowListResponse)
@limiter.limit("100/minute")
async def list_workflows(
    request: Request,
    status: WorkflowStatus | None = None,
    limit: int = 50,
    api_key: str = Depends(verify_api_key),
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
    
    # Add rate limiting
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    
    app.include_router(router)

    @app.on_event("startup")
    async def startup() -> None:
        await service.init()

    @app.get("/healthz")
    @limiter.limit("100/minute")
    async def healthz(request: Request) -> dict[str, str]:
        return {"status": "ok", "service": "orchestrator"}

    return app


app = create_app()
