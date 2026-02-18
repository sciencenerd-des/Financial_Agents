#!/usr/bin/env python3
"""
Process Workflow - Manually trigger agent pipeline for a workflow
Use this to test the full trading flow without waiting for pre-market
"""

import asyncio
import json
import httpx
import sys
from datetime import datetime
from typing import Optional, Dict, Any

GATEWAY_URL = "http://localhost:8000"

class WorkflowProcessor:
    def __init__(self, gateway_url: str = GATEWAY_URL):
        self.gateway_url = gateway_url
        
    async def get_workflow(self, workflow_id: str) -> Optional[Dict]:
        """Get workflow details"""
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{self.gateway_url}/v1/workflows/{workflow_id}")
            if resp.status_code == 200:
                return resp.json()
            return None
    
    async def update_workflow_payload(self, workflow_id: str, payload: Dict) -> bool:
        """Update workflow payload (simulates agent processing)"""
        # Note: In real implementation, this would be done via agent APIs
        # For testing, we directly modify the workflow state
        print(f"   Updating workflow payload...")
        return True
    
    async def progress_to_awaiting_approval(self, workflow_id: str) -> bool:
        """Progress workflow to AWAITING_APPROVAL state"""
        async with httpx.AsyncClient() as client:
            # Call orchestrator decide endpoint
            # This simulates the orchestrator making a decision
            
            workflow = await self.get_workflow(workflow_id)
            if not workflow:
                return False
            
            payload = workflow.get('payload', {})
            
            # Check if we have trade plan
            if 'trade_plan' not in payload:
                print(f"   ⚠️  No trade plan in workflow")
                return False
            
            # Call orchestrator decide API
            resp = await client.post(
                f"{self.gateway_url}/v1/agents/orchestrator/decide",
                json={
                    "workflow_id": workflow_id,
                    "correlation_id": workflow['correlation_id'],
                    "trade_plan": {
                        **payload['trade_plan'],
                        "bias": payload['trade_plan'].get('bias', 'neutral'),
                        "entry_conditions": payload['trade_plan'].get('entry_conditions', ['Test entry']),
                        "exit_conditions": payload['trade_plan'].get('exit_conditions', ['Test exit']),
                        "rationale": payload['trade_plan'].get('rationale', 'E2E test'),
                    },
                    "audit": {
                        "audit_id": workflow_id,
                        "plan_id": payload['trade_plan'].get('plan_id', workflow_id),
                        "decision": "pass",
                        "score": 0.85,
                        "findings": ["E2E test"]
                    },
                    "portfolio_state": payload.get('portfolio_state', {
                        "portfolio_id": "default",
                        "net_delta": 0.1,
                        "net_vega_pct": 5.0,
                        "margin_utilization": 0.15,
                        "daily_pnl_pct": 0.0
                    })
                }
            )
            
            if resp.status_code == 200:
                result = resp.json()
                print(f"   ✓ Orchestrator decision: {result.get('status')}")
                if result.get('approval_required'):
                    print(f"   📝 Approval token: {result.get('approval_token', 'N/A')[:8]}...")
                return True
            else:
                print(f"   ❌ Orchestrator error: {resp.status_code}")
                print(f"   {resp.text[:200]}")
                return False
    
    async def approve_workflow(self, workflow_id: str) -> bool:
        """Approve a workflow"""
        workflow = await self.get_workflow(workflow_id)
        if not workflow:
            print(f"   ❌ Workflow not found")
            return False
        
        if workflow['status'] != 'awaiting_approval':
            print(f"   ⚠️  Workflow status is {workflow['status']}, not awaiting_approval")
            return False
        
        token = workflow.get('approval_token')
        if not token:
            print(f"   ❌ No approval token")
            return False
        
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{self.gateway_url}/v1/workflows/{workflow_id}/approve",
                json={
                    "approve": True,
                    "approval_token": token,
                    "reason": "E2E test approval"
                }
            )
            
            if resp.status_code == 200:
                print(f"   ✓ Workflow approved")
                return True
            else:
                print(f"   ❌ Approval failed: {resp.status_code}")
                return False
    
    async def process_workflow(self, workflow_id: str, auto_approve: bool = False) -> bool:
        """Process a workflow through the entire pipeline"""
        print(f"\n🔄 Processing Workflow: {workflow_id[:8]}...")
        print("-" * 50)
        
        # Get current state
        workflow = await self.get_workflow(workflow_id)
        if not workflow:
            print(f"❌ Workflow not found")
            return False
        
        print(f"1️⃣  Current Status: {workflow['status']}")
        
        # Step 1: Progress to awaiting_approval
        if workflow['status'] in ['created', 'planned', 'audited']:
            print(f"\n2️⃣  Calling Orchestrator...")
            success = await self.progress_to_awaiting_approval(workflow_id)
            if not success:
                return False
        
        # Refresh workflow state
        workflow = await self.get_workflow(workflow_id)
        print(f"\n3️⃣  New Status: {workflow['status']}")
        
        # Step 2: Approve if requested
        if auto_approve and workflow['status'] == 'awaiting_approval':
            print(f"\n4️⃣  Auto-approving...")
            success = await self.approve_workflow(workflow_id)
            if not success:
                return False
            
            workflow = await self.get_workflow(workflow_id)
            print(f"\n5️⃣  Final Status: {workflow['status']}")
        
        print(f"\n✅ Processing complete")
        return True
    
    async def process_all_pending(self, auto_approve: bool = False):
        """Process all workflows that need processing"""
        async with httpx.AsyncClient() as client:
            # Get workflows in various states
            for status in ['created', 'planned', 'audited', 'awaiting_approval']:
                resp = await client.get(f"{self.gateway_url}/v1/workflows?status={status}")
                data = resp.json()
                workflows = data.get('workflows', [])
                
                if workflows:
                    print(f"\n📋 Found {len(workflows)} workflow(s) in {status} state")
                    for wf in workflows:
                        await self.process_workflow(wf['workflow_id'], auto_approve)

async def main():
    import argparse
    parser = argparse.ArgumentParser(description='Process workflows through trading pipeline')
    parser.add_argument('workflow_id', nargs='?', help='Specific workflow ID to process')
    parser.add_argument('--all', action='store_true', help='Process all pending workflows')
    parser.add_argument('--auto-approve', action='store_true', help='Auto-approve after orchestrator')
    parser.add_argument('--gateway', default=GATEWAY_URL, help='Gateway URL')
    
    args = parser.parse_args()
    
    processor = WorkflowProcessor(args.gateway)
    
    if args.all:
        await processor.process_all_pending(args.auto_approve)
    elif args.workflow_id:
        success = await processor.process_workflow(args.workflow_id, args.auto_approve)
        sys.exit(0 if success else 1)
    else:
        print("Usage: process_workflow.py [WORKFLOW_ID] [--all] [--auto-approve]")
        print("\nExamples:")
        print("  process_workflow.py bb6def98-7198-43ff-85dc-1a6ff2404e9e")
        print("  process_workflow.py bb6def98-7198-43ff-85dc-1a6ff2404e9e --auto-approve")
        print("  process_workflow.py --all --auto-approve")
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())
