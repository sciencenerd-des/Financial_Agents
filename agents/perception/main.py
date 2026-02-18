from __future__ import annotations

from fastapi import APIRouter, FastAPI, HTTPException

from agents.perception.service import PerceptionService
from shared.contracts import PerceptionEvaluateRequest, PerceptionEvaluateResponse
from shared.runtime import get_bus, get_market_data_provider, get_memory_store

router = APIRouter()
service = PerceptionService(get_market_data_provider(), get_memory_store(), get_bus())


@router.post("/v1/agents/perception/evaluate", response_model=PerceptionEvaluateResponse)
async def evaluate(request: PerceptionEvaluateRequest) -> PerceptionEvaluateResponse:
    try:
        return await service.evaluate(request)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def create_app() -> FastAPI:
    app = FastAPI(title="Perception Agent", version="v1")
    app.include_router(router)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "service": "perception"}

    return app


app = create_app()
