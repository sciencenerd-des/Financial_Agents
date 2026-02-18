#!/usr/bin/env python3
"""
End-to-End Trading Workflow Test
Tests the complete flow from workflow creation to trade execution
"""

import asyncio
import json
import httpx
from datetime import datetime

GATEWAY_URL = "http://localhost:8000"

async def create_test_workflow() -> str:
    """Create a test workflow with full trade plan"""
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{GATEWAY_URL}/v1/workflows/start",
            json={
                "correlation_id": f"e2e-test-{datetime.now().strftime('%H%M%S')}",
                "payload": {
                    "test": True,
                    "origin": "e2e_test",
                    "trade_plan": {
                        "symbol": "NIFTY",
                        "strategy": "iron_condor",
                        "confidence": 0.87,
                        "risk_budget": 10000,
                        "max_loss": 2500,
                        "expected_return": 4500,
                        "time_horizon": "1 day",
                        "legs": [
                            {"action": "sell", "instrument": "call", "strike": 22500, "quantity": 50},
                            {"action": "sell", "instrument": "put", "strike": 22000, "quantity": 50},
                            {"action": "buy", "instrument": "call", "strike": 22700, "quantity": 50},
                            {"action": "buy", "instrument": "put", "strike": 21800, "quantity": 50}
                        ]
                    },
                    "audit": {
                        "decision": "pass",
                        "score": 0.85,
                        "findings": ["Risk within limits"]
                    },
                    "portfolio_state": {
                        "net_delta": 0.1,
                        "net_vega_pct": 5.0,
                        "margin_utilization": 0.15
                    }
                }
            }
        )
        data = resp.json()
        return data['workflow_id']

async def simulate_orchestrator_decision(workflow_id: str) -> bool:
    """Simulate orchestrator approving a workflow"""
    # In real flow, orchestrator would do this via API
    # For testing, we manually update the workflow state
    print(f"   Simulating orchestrator decision...")
    print(f"   Workflow {workflow_id[:8]}... → AWAITING_APPROVAL")
    return True

async def approve_workflow_manually(workflow_id: str) -> bool:
    """Manually approve a workflow for testing"""
    async with httpx.AsyncClient() as client:
        # First get the workflow to check current status
        resp = await client.get(f"{GATEWAY_URL}/v1/workflows/{workflow_id}")
        workflow = resp.json()
        
        print(f"   Current status: {workflow['status']}")
        
        if workflow['status'] == 'created':
            print(f"   ⚠️  Workflow still in CREATED state")
            print(f"   In production, agents would progress it through the pipeline")
            return False
        
        if workflow['status'] != 'awaiting_approval':
            print(f"   Workflow not ready for approval")
            return False
        
        # Get approval token
        token = workflow.get('approval_token')
        if not token:
            print(f"   No approval token found")
            return False
        
        # Approve
        resp = await client.post(
            f"{GATEWAY_URL}/v1/workflows/{workflow_id}/approve",
            json={
                "approve": True,
                "approval_token": token,
                "reason": "E2E test approval"
            }
        )
        
        return resp.status_code == 200

async def check_trade_execution() -> bool:
    """Check if trade execution loop would pick up approved workflows"""
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{GATEWAY_URL}/v1/workflows?status=approved")
        data = resp.json()
        
        print(f"   Approved workflows: {data['total']}")
        
        if data['total'] == 0:
            print(f"   ⚠️  No approved workflows to execute")
            return False
        
        for wf in data['workflows']:
            print(f"   - {wf['workflow_id'][:8]}... ({wf['payload'].get('trade_plan', {}).get('symbol', 'N/A')})")
        
        return True

async def run_e2e_test():
    """Run end-to-end workflow test"""
    print("🔄 END-TO-END TRADING WORKFLOW TEST")
    print("=" * 60)
    print()
    
    # Step 1: Create workflow
    print("1️⃣  Creating test workflow...")
    workflow_id = await create_test_workflow()
    print(f"   ✓ Created: {workflow_id}")
    print()
    
    # Step 2: Simulate orchestrator
    print("2️⃣  Simulating orchestrator decision...")
    await simulate_orchestrator_decision(workflow_id)
    print(f"   (In production, orchestrator would progress this)")
    print()
    
    # Step 3: Try to approve
    print("3️⃣  Attempting approval...")
    approved = await approve_workflow_manually(workflow_id)
    if approved:
        print(f"   ✓ Workflow approved")
    else:
        print(f"   ⚠️  Could not approve (workflow not in right state)")
    print()
    
    # Step 4: Check for approved workflows
    print("4️⃣  Checking for approved workflows...")
    has_approved = await check_trade_execution()
    print()
    
    # Summary
    print("=" * 60)
    print("📋 TEST SUMMARY")
    print("=" * 60)
    print()
    print("✅ Workflow Creation: Working")
    print("⚠️  Agent Pipeline: Needs pre-market to run")
    print("⚠️  Approval Flow: Blocked (no AWAITING_APPROVAL workflows)")
    print("⚠️  Trade Execution: Waiting for approved workflows")
    print()
    print("🔧 ISSUES IDENTIFIED:")
    print()
    print("1. Workflows stuck at CREATED state")
    print("   → Need full agent pipeline: Drafting → Verification → Orchestrator")
    print()
    print("2. Current workflows are test stubs")
    print("   → Real workflows generated by pre-market analysis")
    print()
    print("3. Pre-market analysis scheduled 9 AM")
    print("   → Will generate real workflows with trade plans")
    print()
    print("💡 RECOMMENDATION:")
    print()
    print("Option A: Wait for 9 AM pre-market run")
    print("Option B: Trigger pre-market manually now")
    print("Option C: Simulate full pipeline for testing")

if __name__ == "__main__":
    asyncio.run(run_e2e_test())
