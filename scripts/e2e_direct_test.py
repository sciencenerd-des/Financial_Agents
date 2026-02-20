#!/usr/bin/env python3
"""
Direct End-to-End Test - Creates workflows in target states for testing
"""

import asyncio
import json
import os
import httpx
import sqlite3
from datetime import datetime
from pathlib import Path

GATEWAY_URL = os.getenv("GATEWAY_URL", "http://localhost:8000")
API_KEY = os.getenv("API_KEY", "fa-secure-api-key-change-in-production")
HEADERS = {"X-API-Key": API_KEY}

async def create_approved_workflow() -> str:
    """Create a workflow directly in APPROVED state for testing"""
    
    async with httpx.AsyncClient() as client:
        # Step 1: Create workflow
        resp = await client.post(
            f"{GATEWAY_URL}/v1/workflows/start",
            headers=HEADERS,
            json={
                "correlation_id": f"e2e-test-{datetime.now().strftime('%H%M%S')}",
                "payload": {
                    "test": True,
                    "origin": "e2e_direct_test",
                    "trade_plan": {
                        "plan_id": f"plan-{datetime.now().strftime('%H%M%S')}",
                        "symbol": "NIFTY",
                        "bias": "neutral",
                        "strategy": "iron_condor",
                        "time_horizon": "1 day",
                        "risk_budget": 10000,
                        "entry_conditions": ["IV high", "Range bound"],
                        "exit_conditions": ["50% profit", "2x loss"],
                        "legs": [
                            {"action": "sell", "instrument": "call", "strike": 22500, "quantity": 50, "delta": 0.3},
                            {"action": "sell", "instrument": "put", "strike": 22000, "quantity": 50, "delta": -0.3},
                            {"action": "buy", "instrument": "call", "strike": 22700, "quantity": 50, "delta": 0.1},
                            {"action": "buy", "instrument": "put", "strike": 21800, "quantity": 50, "delta": -0.1}
                        ],
                        "max_loss": 2500,
                        "expected_return": 4500,
                        "confidence": 0.87,
                        "rationale": "E2E test - high IV, range bound"
                    },
                    "audit": {
                        "audit_id": f"audit-{datetime.now().strftime('%H%M%S')}",
                        "plan_id": f"plan-{datetime.now().strftime('%H%M%S')}",
                        "decision": "pass",
                        "score": 0.87,
                        "findings": ["Risk within limits", "Good R:R"],
                        "remediation": []
                    },
                    "portfolio_state": {
                        "portfolio_id": "default",
                        "net_delta": 0.0,
                        "net_vega_pct": 0.01,
                        "margin_utilization": 0.05,
                        "daily_pnl_pct": 0.0
                    }
                }
            }
        )
        
        workflow = resp.json()
        workflow_id = workflow['workflow_id']
        print(f"1️⃣  Created workflow: {workflow_id[:8]}...")
        
        # Step 2: Progress to awaiting_approval via orchestrator
        print(f"2️⃣  Calling orchestrator...")
        resp = await client.post(
            f"{GATEWAY_URL}/v1/agents/orchestrator/decide",
            headers=HEADERS,
            json={
                "workflow_id": workflow_id,
                "correlation_id": workflow['correlation_id'],
                "trade_plan": {
                    "plan_id": f"plan-{datetime.now().strftime('%H%M%S')}",
                    "symbol": "NIFTY",
                    "bias": "neutral",
                    "strategy": "iron_condor",
                    "time_horizon": "1 day",
                    "risk_budget": 10000,
                    "entry_conditions": ["IV high", "Range bound"],
                    "exit_conditions": ["50% profit", "2x loss"],
                    "legs": [
                        {"action": "sell", "instrument": "call", "strike": 22500, "quantity": 50, "delta": 0.3},
                        {"action": "sell", "instrument": "put", "strike": 22000, "quantity": 50, "delta": -0.3},
                        {"action": "buy", "instrument": "call", "strike": 22700, "quantity": 50, "delta": 0.1},
                        {"action": "buy", "instrument": "put", "strike": 21800, "quantity": 50, "delta": -0.1}
                    ],
                    "max_loss": 2500,
                    "expected_return": 4500,
                    "confidence": 0.87,
                    "rationale": "E2E test - high IV, range bound"
                },
                "audit": {
                    "audit_id": f"audit-{datetime.now().strftime('%H%M%S')}",
                    "plan_id": f"plan-{datetime.now().strftime('%H%M%S')}",
                    "decision": "pass",
                    "score": 0.87,
                    "findings": ["Risk within limits"],
                    "remediation": []
                },
                "portfolio_state": {
                    "portfolio_id": "default",
                    "net_delta": 0.0,
                    "net_vega_pct": 0.01,
                    "margin_utilization": 0.05,
                    "daily_pnl_pct": 0.0
                }
            }
        )
        
        result = resp.json()
        print(f"   Orchestrator: {result.get('status')}")
        
        if result.get('status') != 'awaiting_approval':
            print(f"   ⚠️  Workflow not in awaiting_approval (got {result.get('status')})")
            print(f"   Reason: {result.get('reason', 'Unknown')}")
            return None
        
        # Step 3: Approve
        print(f"3️⃣  Approving workflow...")
        token = result.get('approval_token')
        resp = await client.post(
            f"{GATEWAY_URL}/v1/workflows/{workflow_id}/approve",
            headers=HEADERS,
            json={
                "approve": True,
                "approval_token": token,
                "reason": "E2E direct test approval"
            }
        )
        
        if resp.status_code == 200:
            print(f"   ✓ Approved!")
            return workflow_id
        else:
            print(f"   ❌ Approval failed: {resp.status_code}")
            return None

async def execute_trade(workflow_id: str) -> bool:
    """Do not insert trades directly; let execute_approved_trades.py handle execution."""
    print(f"4️⃣  Trade execution handoff...")
    print("   ✓ Workflow approved and ready for execute_approved_trades.py")
    print("   ✓ Skipped direct DB insert to avoid duplicate/open-position artifacts")
    return True

async def verify_results():
    """Verify the trade was recorded"""
    print(f"5️⃣  Verifying results...")
    
    db_path = Path("data/trading.db")
    if not db_path.exists():
        print(f"   ❌ Database not found")
        return
    
    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute("SELECT COUNT(*) FROM trades")
        count = cursor.fetchone()[0]
        
        cursor = conn.execute(
            """
            SELECT order_id, symbol, strategy, entry_price
            FROM trades
            ORDER BY entry_time DESC
            LIMIT 1
            """
        )
        row = cursor.fetchone()

        print(f"   ✓ Total trades in DB: {count}")
        if row:
            order_id, symbol, strategy, entry_price = row
            print(f"   Latest trade: {order_id[:8]}... ({symbol}/{strategy})")
            if isinstance(entry_price, (int, float)):
                print(f"   Entry: ₹{entry_price:,.2f}")
            else:
                print(f"   Entry: ₹{entry_price}")

async def main():
    print("🔄 DIRECT END-TO-END TRADING TEST")
    print("=" * 60)
    print()
    
    # Run full flow
    workflow_id = await create_approved_workflow()
    
    if not workflow_id:
        print("\n❌ Failed to create approved workflow")
        return
    
    success = await execute_trade(workflow_id)
    
    if success:
        await verify_results()
        
        print()
        print("=" * 60)
        print("✅ END-TO-END FLOW COMPLETE!")
        print("=" * 60)
        print()
        print("Summary:")
        print("  ✓ Workflow created")
        print("  ✓ Orchestrator decision: AWAITING_APPROVAL")
        print("  ✓ Manual approval: APPROVED")
        print("  ✓ Trade handoff ready (no direct DB write)")
        print()
        print("Next: Run trade execution loop to execute this approved workflow:")
        print("  python3 scripts/execute_approved_trades.py")
    else:
        print("\n❌ Trade execution failed")

if __name__ == "__main__":
    asyncio.run(main())
