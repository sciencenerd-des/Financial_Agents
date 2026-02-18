from __future__ import annotations

from fastapi import APIRouter, FastAPI, HTTPException

from agents.translation.service import TranslationService
from shared.contracts import TranslationNarrateRequest, TranslationNarrateResponse
from shared.runtime import get_bus, get_llm_client, get_memory_store

router = APIRouter()
service = TranslationService(get_llm_client(), get_memory_store(), get_bus())


@router.post("/v1/agents/translation/narrate", response_model=TranslationNarrateResponse)
async def narrate(request: TranslationNarrateRequest) -> TranslationNarrateResponse:
    try:
        return await service.narrate(request)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def create_app() -> FastAPI:
    app = FastAPI(title="Translation Agent", version="v1")
    app.include_router(router)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "service": "translation"}

    return app


app = create_app()
