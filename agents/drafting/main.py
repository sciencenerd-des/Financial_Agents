from __future__ import annotations

from fastapi import APIRouter, FastAPI, HTTPException

from agents.drafting.service import DraftingService
from shared.contracts import DraftingPlanRequest, DraftingPlanResponse
from shared.runtime import get_bus, get_llm_client, get_memory_store

router = APIRouter()
service = DraftingService(get_llm_client(), get_memory_store(), get_bus())


@router.post("/v1/agents/drafting/plan", response_model=DraftingPlanResponse)
async def plan(request: DraftingPlanRequest) -> DraftingPlanResponse:
    try:
        return await service.plan(request)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def create_app() -> FastAPI:
    app = FastAPI(title="Drafting Agent", version="v1")
    app.include_router(router)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "service": "drafting"}

    return app


app = create_app()
