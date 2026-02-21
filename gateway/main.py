from __future__ import annotations

import os
from fastapi import FastAPI, Security, Depends, Request, HTTPException
from fastapi.security import APIKeyHeader
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from agents.drafting.main import router as drafting_router
from agents.orchestrator.main import router as orchestrator_router, service as orchestrator_service, verify_api_key as orchestrator_verify_api_key
from agents.perception.main import router as perception_router
from agents.translation.main import router as translation_router
from agents.verification.main import router as verification_router

# Rate limiting setup
limiter = Limiter(key_func=get_remote_address)

# API Key authentication setup
API_KEY = os.getenv('API_KEY')
api_key_header = APIKeyHeader(name='X-API-Key', auto_error=False)

def verify_api_key(api_key: str = Security(api_key_header)):
    """Verify the API key from X-API-Key header."""
    # In local/test mode, allow missing API_KEY to keep dev/test flows functional.
    app_env = os.getenv("APP_ENV", "dev").lower()
    if not API_KEY and app_env in {"dev", "test"}:
        return "dev-bypass"

    if not API_KEY:
        raise HTTPException(status_code=500, detail='API_KEY not configured on server')
    if api_key != API_KEY:
        raise HTTPException(status_code=401, detail='Invalid or missing API key')
    return api_key


app = FastAPI(title="Financial Agents Gateway", version="v1")

# Add rate limiting
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Include routers with authentication
app.include_router(perception_router, dependencies=[Depends(verify_api_key)])
app.include_router(drafting_router, dependencies=[Depends(verify_api_key)])
app.include_router(verification_router, dependencies=[Depends(verify_api_key)])
app.include_router(orchestrator_router, dependencies=[Depends(verify_api_key)])
app.include_router(translation_router, dependencies=[Depends(verify_api_key)])


@app.on_event("startup")
async def startup() -> None:
    await orchestrator_service.init()


@app.get("/healthz")
@limiter.limit("100/minute")
async def healthz(request: Request) -> dict[str, str]:
    return {"status": "ok", "service": "gateway"}
