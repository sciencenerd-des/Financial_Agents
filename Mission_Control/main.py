#!/usr/bin/env python3
"""
Mission Control FastAPI Backend
API wrapper for trading metrics, P&L calculations, and risk analysis
"""

import os
from fastapi import FastAPI, HTTPException, Security, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from contextlib import asynccontextmanager
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
import uvicorn
import asyncio
from concurrent.futures import ThreadPoolExecutor

# Import the data store
from data_store import DataStore

# Global data store instance and thread pool
data_store: DataStore = None
thread_pool = ThreadPoolExecutor(max_workers=4)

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
    # Startup - initialize data store
    store = get_data_store()
    print("✅ Mission Control Data Store connected")
    yield
    # Shutdown
    global data_store
    if data_store:
        data_store.close()
        data_store = None
        print("✅ Mission Control Data Store disconnected")


app = FastAPI(
    title="Mission Control API",
    version="1.0.0",
    description="API for trading metrics, P&L calculations, and risk analysis",
    lifespan=lifespan
)

# Add rate limiting
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS for localhost:3000, 3001, 3002, 3010
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001", "http://localhost:3002", "http://localhost:3010"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def run_sync(func, *args, **kwargs):
    """Run a synchronous function in thread pool"""
    store = get_data_store()  # Ensure data_store is initialized
    loop = asyncio.get_event_loop()
    return loop.run_in_executor(thread_pool, lambda: func(*args, **kwargs))


@app.get("/api/v1/trades")
@limiter.limit("100/minute")
async def get_trades(request: Request, status: str = None, api_key: str = Depends(verify_api_key)):
    """
    Get trading data with optional status filter.
    
    Args:
        status: Filter by trade status ('open', 'closed', or None for all)
    
    Returns:
        Trading data including open/closed trades and summary
    """
    try:
        result = await run_sync(data_store.get_trading_data, status)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get trades: {str(e)}")


@app.get("/api/v1/pnl")
async def get_pnl(period: str = "daily"):
    """
    Get P&L metrics.
    
    Args:
        period: Period for P&L calculation ('daily', 'weekly', 'monthly', 'yearly', 'all')
    
    Returns:
        P&L metrics including realized, unrealized, total, win rate, etc.
    """
    try:
        result = await run_sync(data_store.get_pnl, period)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get P&L: {str(e)}")


@app.get("/api/v1/agents")
async def get_agents(status: str = None):
    """
    Get agent status summary.
    
    Args:
        status: Filter by agent status ('running', 'completed', 'failed', 'pending')
    
    Returns:
        Agent status data including counts and individual agent details
    """
    try:
        result = await run_sync(data_store.get_agent_status, status)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get agents: {str(e)}")


@app.get("/api/v1/cron-jobs")
async def get_cron_jobs():
    """
    Get all cron jobs.
    
    Returns:
        List of cron jobs with their schedules, status, and execution details
    """
    try:
        result = await run_sync(data_store.get_cron_jobs)
        return {"jobs": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get cron jobs: {str(e)}")


@app.get("/api/v1/security")
async def get_security_status(severity: str = None, status: str = None):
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
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get security status: {str(e)}")


# Additional endpoints for extended functionality

@app.get("/api/v1/risk-metrics")
async def get_risk_metrics():
    """
    Get comprehensive risk metrics.
    
    Returns:
        Risk metrics including max drawdown, Sharpe ratio, VaR, etc.
    """
    try:
        result = await run_sync(data_store.get_risk_metrics)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get risk metrics: {str(e)}")


@app.get("/api/v1/system-status")
async def get_system_status():
    """
    Get overall system status.
    
    Returns:
        System status including gateway, database, and timestamp info
    """
    try:
        result = await run_sync(data_store.get_system_status)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get system status: {str(e)}")


@app.get("/api/v1/realtime-pnl")
async def get_realtime_pnl():
    """
    Get real-time P&L summary across multiple periods.
    
    Returns:
        Real-time P&L data for daily, weekly, monthly, and all-time periods
    """
    try:
        result = await run_sync(data_store.get_realtime_pnl)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get realtime P&L: {str(e)}")


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "Mission Control API"}


@app.get("/")
async def root():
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
        ]
    }


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)
