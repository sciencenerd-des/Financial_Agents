#!/usr/bin/env python3
"""
Mission Control FastAPI Backend
API wrapper for trading metrics, P&L calculations, and risk analysis

Security Features:
- CSRF Protection
- Security Headers
- Secure Logging
- Audit Logging
- Request Timeouts
- Rate Limiting (slowapi)
- API Key Authentication
"""

import os
from contextlib import asynccontextmanager
from typing import Optional

import uvicorn
import asyncio
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, HTTPException, Request, Depends, Security
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

# Import security utilities
from shared.security import (
    get_secure_logger,
    AuditLogger,
    add_security_middleware,
    safe_error_response,
    SENSITIVE_FIELDS
)

# Import the data store
from data_store import DataStore

# Initialize secure logger
logger = get_secure_logger('mission_control')
audit_logger = AuditLogger(logger)

# Global data store instance and thread pool
data_store: DataStore = None
thread_pool = ThreadPoolExecutor(max_workers=4)

# Track system start time for health checks
_system_start_time = None

# Rate limiting setup
limiter = Limiter(key_func=get_remote_address)

# API Key authentication setup
API_KEY = os.getenv('API_KEY')
api_key_header = APIKeyHeader(name='X-API-Key', auto_error=False)

def verify_api_key(api_key: str = Security(api_key_header)):
    """Verify the API key from X-API-Key header"""
    if not API_KEY:
        raise HTTPException(status_code=500, detail='API_KEY not configured on server')
    if api_key != API_KEY:
        raise HTTPException(status_code=401, detail='Invalid or missing API key')
    return api_key


def get_data_store() -> DataStore:
    """Get or create the global data store instance"""
    global data_store
    if data_store is None:
        data_store = DataStore()
        data_store.connect()
    return data_store


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifespan - startup and shutdown"""
    import time
    global _system_start_time
    
    # Startup - initialize data store
    _system_start_time = time.time()
    store = get_data_store()
    logger.info("Mission Control Data Store connected")
    audit_logger.log_security_event(
        'SYSTEM_STARTUP',
        'info',
        {'message': 'Mission Control API started'}
    )
    yield
    # Shutdown
    global data_store
    if data_store:
        data_store.close()
        data_store = None
        logger.info("Mission Control Data Store disconnected")
        audit_logger.log_security_event(
            'SYSTEM_SHUTDOWN',
            'info',
            {'message': 'Mission Control API shutting down'}
        )


app = FastAPI(
    title="Mission Control API",
    version="1.0.0",
    description="API for trading metrics, P&L calculations, and risk analysis",
    lifespan=lifespan
)

# Add rate limiting
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Add security middleware
add_security_middleware(
    app,
    allowed_hosts=['localhost', '*.localhost', '127.0.0.1'],
    cors_origins=[
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:3002",
        "http://localhost:3010"
    ],
    timeout_seconds=30.0,
    rate_limit_per_minute=60
)


def run_sync(func, *args, **kwargs):
    """Run a synchronous function in thread pool"""
    store = get_data_store()  # Ensure data_store is initialized
    loop = asyncio.get_event_loop()
    return loop.run_in_executor(thread_pool, lambda: func(*args, **kwargs))


async def get_request_context(request: Request) -> dict:
    """Extract request context for audit logging."""
    forwarded = request.headers.get('X-Forwarded-For')
    client_ip = forwarded.split(',')[0].strip() if forwarded else (
        request.client.host if request.client else 'unknown'
    )
    return {
        'client_ip': client_ip,
        'user_agent': request.headers.get('User-Agent', 'unknown'),
        'path': request.url.path,
        'method': request.method
    }


@app.get("/api/v1/trades")
@limiter.limit("100/minute")
async def get_trades(request: Request, status: Optional[str] = None, api_key: str = Depends(verify_api_key)):
    """
    Get trading data with optional status filter.
    
    Args:
        status: Filter by trade status ('open', 'closed', or None for all)
    
    Returns:
        Trading data including open/closed trades and summary
    """
    try:
        result = await run_sync(data_store.get_trading_data, status)
        audit_logger.log_data_access('trades', 'read', 'system', request)
        return result
    except Exception as e:
        logger.error(f"Failed to get trades: {type(e).__name__}")
        audit_logger.log_security_event(
            'DATA_ACCESS_ERROR',
            'error',
            {'resource': 'trades', 'error_type': type(e).__name__},
            request
        )
        raise HTTPException(status_code=500, detail="Failed to retrieve trading data")


@app.get("/api/v1/pnl")
@limiter.limit("100/minute")
async def get_pnl(request: Request, period: str = "daily", api_key: str = Depends(verify_api_key)):
    """
    Get P&L metrics.
    
    Args:
        period: Period for P&L calculation ('daily', 'weekly', 'monthly', 'yearly', 'all')
    
    Returns:
        P&L metrics including realized, unrealized, total, win rate, etc.
    """
    try:
        result = await run_sync(data_store.get_pnl, period)
        audit_logger.log_data_access('pnl', 'read', 'system', request)
        return result
    except Exception as e:
        logger.error(f"Failed to get P&L: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Failed to retrieve P&L data")


@app.get("/api/v1/agents")
@limiter.limit("100/minute")
async def get_agents(request: Request, status: Optional[str] = None, api_key: str = Depends(verify_api_key)):
    """
    Get agent status summary.
    
    Args:
        status: Filter by agent status ('running', 'completed', 'failed', 'pending')
    
    Returns:
        Agent status data including counts and individual agent details
    """
    try:
        result = await run_sync(data_store.get_agent_status, status)
        audit_logger.log_data_access('agents', 'read', 'system', request)
        return result
    except Exception as e:
        logger.error(f"Failed to get agents: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Failed to retrieve agent data")


@app.get("/api/v1/cron-jobs")
@limiter.limit("100/minute")
async def get_cron_jobs(request: Request, api_key: str = Depends(verify_api_key)):
    """
    Get all cron jobs.
    
    Returns:
        List of cron jobs with their schedules, status, and execution details
    """
    try:
        result = await run_sync(data_store.get_cron_jobs)
        audit_logger.log_data_access('cron_jobs', 'read', 'system', request)
        return {"jobs": result}
    except Exception as e:
        logger.error(f"Failed to get cron jobs: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Failed to retrieve cron jobs")


@app.get("/api/v1/security")
@limiter.limit("100/minute")
async def get_security_status(
    request: Request,
    severity: Optional[str] = None,
    status: Optional[str] = None,
    api_key: str = Depends(verify_api_key)
):
    """
    Get security audit status.
    
    Args:
        severity: Filter by severity ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')
        status: Filter by issue status ('Pending', 'In Progress', 'Fixed')
    
    Returns:
        Security issues and statistics
    """
    try:
        result = await run_sync(data_store.get_security_status, severity, status)
        audit_logger.log_data_access('security_status', 'read', 'system', request)
        return result
    except Exception as e:
        logger.error(f"Failed to get security status: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Failed to retrieve security status")


@app.get("/api/v1/risk-metrics")
@limiter.limit("100/minute")
async def get_risk_metrics(request: Request, api_key: str = Depends(verify_api_key)):
    """
    Get comprehensive risk metrics.
    
    Returns:
        Risk metrics including max drawdown, Sharpe ratio, VaR, etc.
    """
    try:
        result = await run_sync(data_store.get_risk_metrics)
        audit_logger.log_data_access('risk_metrics', 'read', 'system', request)
        return result
    except Exception as e:
        logger.error(f"Failed to get risk metrics: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Failed to retrieve risk metrics")


@app.get("/api/v1/system-status")
@limiter.limit("100/minute")
async def get_system_status(request: Request, api_key: str = Depends(verify_api_key)):
    """
    Get overall system status.
    
    Returns:
        System status including gateway, database, and timestamp info
    """
    try:
        result = await run_sync(data_store.get_system_status)
        audit_logger.log_data_access('system_status', 'read', 'system', request)
        return result
    except Exception as e:
        logger.error(f"Failed to get system status: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Failed to retrieve system status")


@app.get("/api/v1/realtime-pnl")
@limiter.limit("100/minute")
async def get_realtime_pnl(request: Request, api_key: str = Depends(verify_api_key)):
    """
    Get real-time P&L summary across multiple periods.
    
    Returns:
        Real-time P&L data for daily, weekly, monthly, and all-time periods
    """
    try:
        result = await run_sync(data_store.get_realtime_pnl)
        audit_logger.log_data_access('realtime_pnl', 'read', 'system', request)
        return result
    except Exception as e:
        logger.error(f"Failed to get realtime P&L: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Failed to retrieve real-time P&L")


@app.get("/health")
@limiter.limit("100/minute")
async def health_check(request: Request):
    """Health check endpoint"""
    import time
    uptime = time.time() - _system_start_time if _system_start_time else 0
    
    # Check database connectivity
    db_status = "healthy" if data_store and hasattr(data_store, 'is_connected') and data_store.is_connected else "unknown"
    
    return {
        "status": "healthy",
        "service": "Mission Control API",
        "version": "1.0.0",
        "uptime_seconds": round(uptime, 2),
        "database": db_status
    }


@app.get("/")
@limiter.limit("100/minute")
async def root(request: Request):
    """Root endpoint - API info"""
    return {
        "name": "Mission Control API",
        "version": "1.0.0",
        "endpoints": [
            "/api/v1/trades",
            "/api/v1/pnl",
            "/api/v1/agents",
            "/api/v1/cron-jobs",
            "/api/v1/security",
            "/api/v1/risk-metrics",
            "/api/v1/system-status",
            "/api/v1/realtime-pnl",
            "/health"
        ],
        "security_features": [
            "CSRF Protection",
            "Security Headers",
            "Secure Logging",
            "Audit Logging",
            "Request Timeouts (30s)",
            "Rate Limiting (100 req/min via slowapi)",
            "API Key Authentication (X-API-Key)"
        ]
    }


# Global exception handler for uncaught exceptions
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Handle uncaught exceptions without leaking sensitive information."""
    import traceback
    
    # Log the full exception securely (redacts sensitive data)
    logger.exception(f"Unhandled exception in {request.method} {request.url.path}")
    
    # Log to audit
    audit_logger.log_security_event(
        'UNHANDLED_EXCEPTION',
        'error',
        {
            'path': request.url.path,
            'method': request.method,
            'error_type': type(exc).__name__
        },
        request
    )
    
    # Return safe error response (no sensitive info)
    return JSONResponse(
        status_code=500,
        content=safe_error_response(exc, include_details=False)
    )


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)
