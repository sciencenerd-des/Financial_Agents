from __future__ import annotations

from fastapi import FastAPI

from agents.drafting.main import router as drafting_router
from agents.orchestrator.main import router as orchestrator_router, service as orchestrator_service
from agents.perception.main import router as perception_router
from agents.translation.main import router as translation_router
from agents.verification.main import router as verification_router


app = FastAPI(title="Financial Agents Gateway", version="v1")
app.include_router(perception_router)
app.include_router(drafting_router)
app.include_router(verification_router)
app.include_router(orchestrator_router)
app.include_router(translation_router)


@app.on_event("startup")
async def startup() -> None:
    await orchestrator_service.init()


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok", "service": "gateway"}
