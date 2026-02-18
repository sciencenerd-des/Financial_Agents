#!/usr/bin/env python3
"""
Paper Trading Auto-Approval Engine
Automatically approves high-confidence trades for paper trading
"""

import asyncio
import json
import sys
from datetime import datetime
from typing import Optional, Dict, Any
import httpx

# Auto-approval rules
AUTO_APPROVAL_RULES = {
    'min_confidence': 0.85,      # 85% confidence threshold
    'min_risk_reward': 1.5,       # R:R must be >= 1.5
    'max_position_size': 0.10,    # Max 10% of capital per trade
    'allowed_strategies': [        # Whitelist strategies
        'iron_condor',
        'bull_call_spread',
        'bear_put_spread',
        'long_straddle',
        'long_strangle',
        'covered_call'
    ],
    'blocked_symbols': []          # Blacklist (empty = none)
}

class PaperTradingEngine:
    def __init__(self, gateway_url: str = "http://localhost:8000"):
        self.gateway_url = gateway_url
        self.approved_trades = []
        
    async def get_pending_workflows(self) -> list:
        """Fetch workflows awaiting approval"""
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{self.gateway_url}/v1/workflows?status=awaiting_approval")
            resp.raise_for_status()
            data = resp.json()
            return data.get('workflows', [])
    
    def evaluate_trade(self, workflow: Dict) -> tuple[bool, str]:
        """
        Evaluate if trade should be auto-approved
        Returns: (should_approve, reason)
        """
        payload = workflow.get('payload', {})
        trade_plan = payload.get('trade_plan', {})
        audit = payload.get('audit', {})
        
        # Extract metrics
        confidence = trade_plan.get('confidence', 0)
        strategy = trade_plan.get('strategy', '').lower()
        symbol = trade_plan.get('symbol', '')
        max_loss = trade_plan.get('max_loss', 0)
        expected_return = trade_plan.get('expected_return', 0)
        
        # Calculate risk/reward
        risk_reward = expected_return / max_loss if max_loss > 0 else 0
        
        # Check rules
        checks = []
        
        # 1. Confidence check
        if confidence >= AUTO_APPROVAL_RULES['min_confidence']:
            checks.append(f"✓ Confidence: {confidence:.0%} >= {AUTO_APPROVAL_RULES['min_confidence']:.0%}")
        else:
            return False, f"✗ Confidence too low: {confidence:.0%} < {AUTO_APPROVAL_RULES['min_confidence']:.0%}"
        
        # 2. Risk/Reward check
        if risk_reward >= AUTO_APPROVAL_RULES['min_risk_reward']:
            checks.append(f"✓ R:R: {risk_reward:.1f} >= {AUTO_APPROVAL_RULES['min_risk_reward']}")
        else:
            return False, f"✗ R:R too low: {risk_reward:.1f} < {AUTO_APPROVAL_RULES['min_risk_reward']}"
        
        # 3. Strategy check
        allowed = any(s in strategy for s in AUTO_APPROVAL_RULES['allowed_strategies'])
        if allowed:
            checks.append(f"✓ Strategy allowed: {strategy}")
        else:
            return False, f"✗ Strategy not in whitelist: {strategy}"
        
        # 4. Symbol check
        if symbol not in AUTO_APPROVAL_RULES['blocked_symbols']:
            checks.append(f"✓ Symbol allowed: {symbol}")
        else:
            return False, f"✗ Symbol blocked: {symbol}"
        
        # 5. Audit check
        audit_decision = audit.get('decision', '')
        if audit_decision in ['pass', 'warn']:
            checks.append(f"✓ Audit: {audit_decision}")
        else:
            return False, f"✗ Audit failed: {audit_decision}"
        
        return True, "\n".join(checks)
    
    async def approve_workflow(self, workflow_id: str, approval_token: str) -> bool:
        """Approve a workflow via API"""
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{self.gateway_url}/v1/workflows/{workflow_id}/approve",
                json={
                    "approve": True,
                    "approval_token": approval_token,
                    "reason": "Auto-approved by paper trading engine (high confidence)"
                }
            )
            return resp.status_code == 200
    
    async def run(self, dry_run: bool = False):
        """Main execution loop"""
        print("📊 Paper Trading Auto-Approval Engine")
        print("="*50)
        print(f"Time: {datetime.now().isoformat()}")
        print(f"Mode: {'DRY RUN (no actual approvals)' if dry_run else 'LIVE'}")
        print()
        
        # Fetch pending workflows
        print("🔍 Checking for pending approvals...")
        workflows = await self.get_pending_workflows()
        
        if not workflows:
            print("   No workflows awaiting approval.")
            return
        
        print(f"   Found {len(workflows)} workflow(s) awaiting approval")
        print()
        
        # Evaluate each workflow
        approved = 0
        rejected = 0
        
        for wf in workflows:
            wf_id = wf['workflow_id']
            token = wf.get('approval_token', '')
            
            print(f"⚖️  Evaluating: {wf_id[:8]}...")
            
            should_approve, reason = self.evaluate_trade(wf)
            
            print(f"   {reason.replace(chr(10), chr(10) + '   ')}")
            
            if should_approve:
                if dry_run:
                    print(f"   📝 DRY RUN: Would approve")
                else:
                    success = await self.approve_workflow(wf_id, token)
                    if success:
                        print(f"   ✅ APPROVED for paper trading")
                        approved += 1
                    else:
                        print(f"   ❌ Approval failed")
            else:
                print(f"   ⏸️  Kept pending for manual review")
                rejected += 1
            
            print()
        
        # Summary
        print("="*50)
        print(f"📈 Summary: {approved} approved, {rejected} pending")
        print()
        
        return approved, rejected

def main():
    import argparse
    parser = argparse.ArgumentParser(description='Paper trading auto-approval')
    parser.add_argument('--dry-run', action='store_true', help='Evaluate without approving')
    parser.add_argument('--gateway', default='http://localhost:8000', help='Gateway URL')
    parser.add_argument('--min-confidence', type=float, help='Override min confidence')
    parser.add_argument('--min-rr', type=float, help='Override min R:R')
    
    args = parser.parse_args()
    
    # Override rules if specified
    if args.min_confidence:
        AUTO_APPROVAL_RULES['min_confidence'] = args.min_confidence
    if args.min_rr:
        AUTO_APPROVAL_RULES['min_risk_reward'] = args.min_rr
    
    engine = PaperTradingEngine(gateway_url=args.gateway)
    
    try:
        asyncio.run(engine.run(dry_run=args.dry_run))
    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
