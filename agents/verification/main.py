from __future__ import annotations

from fastapi import APIRouter, FastAPI, HTTPException

from agents.verification.service import VerificationService
from shared.config import get_settings
from shared.contracts import VerificationAuditRequest, VerificationAuditResponse
from shared.runtime import get_bus, get_memory_store

router = APIRouter()
service = VerificationService(get_memory_store(), get_bus(), get_settings())


@router.post("/v1/agents/verification/audit", response_model=VerificationAuditResponse)
async def audit(request: VerificationAuditRequest) -> VerificationAuditResponse:
    try:
        return await service.audit(request)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def create_app() -> FastAPI:
    app = FastAPI(title="Verification Agent", version="v1")
    app.include_router(router)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "service": "verification"}

    return app


app = create_app()
