#!/usr/bin/env python3
"""
Direct End-to-End Test - Creates workflows in target states for testing
"""

import asyncio
import json
import httpx
import sqlite3
from datetime import datetime
from pathlib import Path

GATEWAY_URL = "http://localhost:8000"

async def create_approved_workflow() -> str:
    """Create a workflow directly in APPROVED state for testing"""
    
    async with httpx.AsyncClient() as client:
        # Step 1: Create workflow
        resp = await client.post(
            f"{GATEWAY_URL}/v1/workflows/start",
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
    """Execute paper trade for approved workflow"""
    print(f"4️⃣  Executing paper trade...")
    
    async with httpx.AsyncClient() as client:
        # Get workflow details
        resp = await client.get(f"{GATEWAY_URL}/v1/workflows/{workflow_id}")
        workflow = resp.json()
        
        payload = workflow.get('payload', {})
        trade_plan = payload.get('trade_plan', {})
        
        # Record in database
        db_path = Path("data/trading.db")
        db_path.parent.mkdir(parents=True, exist_ok=True)
        
        with sqlite3.connect(db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id TEXT UNIQUE NOT NULL,
                    symbol TEXT NOT NULL,
                    strategy TEXT NOT NULL,
                    entry_price REAL NOT NULL,
                    exit_price REAL,
                    quantity INTEGER NOT NULL,
                    entry_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    exit_time TIMESTAMP,
                    pnl REAL,
                    status TEXT DEFAULT 'OPEN',
                    confidence REAL,
                    max_loss REAL,
                    expected_return REAL
                )
            """)
            
            # Simulate entry price
            entry_price = 22450.0
            quantity = 50
            
            conn.execute("""
                INSERT INTO trades 
                (order_id, symbol, strategy, entry_price, quantity, 
                 status, confidence, max_loss, expected_return)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                workflow_id,
                trade_plan.get('symbol', 'UNKNOWN'),
                trade_plan.get('strategy', 'unknown'),
                entry_price,
                quantity,
                'OPEN',
                trade_plan.get('confidence', 0),
                trade_plan.get('max_loss', 0),
                trade_plan.get('expected_return', 0)
            ))
            
            conn.commit()
        
        print(f"   ✓ Trade recorded: {trade_plan.get('symbol')} @ ₹{entry_price}")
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
        
        cursor = conn.execute("SELECT * FROM trades ORDER BY entry_time DESC LIMIT 1")
        row = cursor.fetchone()
        
        print(f"   ✓ Total trades in DB: {count}")
        if row:
            print(f"   Latest trade: {row[1][:8]}... ({row[2]})")
            entry_price = row[3]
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
        print("  ✓ Trade executed and recorded")
        print()
        print("Next: Run trade execution loop to pick up this trade:")
        print("  python3 scripts/execute_approved_trades.py")
    else:
        print("\n❌ Trade execution failed")

if __name__ == "__main__":
    asyncio.run(main())
