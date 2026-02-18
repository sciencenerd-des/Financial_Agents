#!/usr/bin/env python3
"""
Paper Trading Auto-Approval Engine
Automatically approves high-confidence trades for paper trading
"""

import asyncio
import json
import sys
import os
from datetime import datetime
from typing import Optional, Dict, Any
import httpx

# Auto-approval rules - RISK REWARD UPDATED TO 1.85
AUTO_APPROVAL_RULES = {
    'min_confidence': 0.85,       # 85% confidence threshold
    'min_risk_reward': 1.85,      # UPDATED: R:R must be >= 1.85 (was 1.5)
    'max_position_size': 0.10,    # Max 10% of capital per trade
    'allowed_strategies': [        # Whitelist strategies
        'iron_condor',
        'bull_call_spread',
        'bear_put_spread',
        'long_straddle',
        'long_strangle',
        'covered_call',
        'short_straddle',           # Intraday scalping
        'short_strangle',           # Intraday scalping
        'scalp_calls',              # Intraday scalping
        'scalp_puts',               # Intraday scalping
        'vwap_bounce',              # Intraday scalping
        'opening_range_breakout'    # Intraday scalping
    ],
    'blocked_symbols': []          # Blacklist (empty = none)
}

# Load from environment with validation
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')
if not TELEGRAM_CHAT_ID:
    print("⚠️  Warning: TELEGRAM_CHAT_ID not set, using default")
    TELEGRAM_CHAT_ID = "1824313419"  # Fallback for development

class PaperTradingEngine:
    def __init__(self, gateway_url: str = "http://localhost:8000"):
        self.gateway_url = gateway_url
        self.approved_trades = []
        
    async def get_pending_workflows(self) -> list:
        """Fetch workflows awaiting approval"""
        async with httpx.AsyncClient(timeout=30.0) as client:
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
        if symbol in AUTO_APPROVAL_RULES['blocked_symbols']:
            return False, f"✗ Symbol blocked: {symbol}"
        
        return True, " | ".join(checks)
    
    async def approve_workflow(self, workflow_id: str) -> bool:
        """Approve a workflow for paper trading"""
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self.gateway_url}/v1/workflows/{workflow_id}/approve",
                json={
                    'approved_by': 'auto_approval_engine',
                    'reason': 'Auto-approved: Meets all criteria (confidence >= 85%, R:R >= 1.85)',
                    'mode': 'paper'
                }
            )
            return resp.status_code == 200
    
    async def run(self, dry_run: bool = False):
        """Main execution loop"""
        print("📊 Paper Trading Auto-Approval Engine")
        print("=" * 60)
        print(f"Time: {datetime.now().isoformat()}")
        print(f"Mode: {'DRY RUN' if dry_run else 'LIVE'}")
        print(f"Min Confidence: {AUTO_APPROVAL_RULES['min_confidence']:.0%}")
        print(f"Min Risk:Reward: {AUTO_APPROVAL_RULES['min_risk_reward']}")
        print()
        
        # Get pending workflows
        print("🔍 Fetching pending workflows...")
        try:
            workflows = await asyncio.wait_for(
                self.get_pending_workflows(),
                timeout=45.0
            )
        except asyncio.TimeoutError:
            print("❌ Timeout fetching workflows")
            return
        
        if not workflows:
            print("   No pending workflows found.")
            return
        
        print(f"   Found {len(workflows)} pending workflow(s)")
        print()
        
        approved_count = 0
        rejected_count = 0
        
        for workflow in workflows:
            workflow_id = workflow.get('workflow_id', 'unknown')
            payload = workflow.get('payload', {})
            trade_plan = payload.get('trade_plan', {})
            
            symbol = trade_plan.get('symbol', 'UNKNOWN')
            strategy = trade_plan.get('strategy', 'unknown')
            
            print(f"📋 {workflow_id[:8]}... {symbol} ({strategy})")
            
            # Evaluate
            should_approve, reason = self.evaluate_trade(workflow)
            print(f"   {reason}")
            
            if should_approve:
                if dry_run:
                    print(f"   📝 DRY RUN: Would approve")
                    approved_count += 1
                else:
                    success = await self.approve_workflow(workflow_id)
                    if success:
                        print(f"   ✅ Approved for paper trading")
                        approved_count += 1
                        self.approved_trades.append(workflow_id)
                    else:
                        print(f"   ❌ Failed to approve")
            else:
                rejected_count += 1
                print(f"   ⏭️  Rejected (requires manual review)")
            
            print()
        
        # Summary
        print("=" * 60)
        print(f"📈 Summary: {approved_count} approved, {rejected_count} rejected")
        print(f"   Total evaluated: {len(workflows)}")
        print()
        
        return {
            'total': len(workflows),
            'approved': approved_count,
            'rejected': rejected_count,
            'approved_ids': self.approved_trades
        }

def main():
    import argparse
    parser = argparse.ArgumentParser(description='Paper Trading Auto-Approval Engine')
    parser.add_argument('--dry-run', action='store_true', help='Test without approving')
    parser.add_argument('--gateway', default='http://localhost:8000', help='Gateway URL')
    
    args = parser.parse_args()
    
    engine = PaperTradingEngine(gateway_url=args.gateway)
    
    try:
        result = asyncio.run(engine.run(dry_run=args.dry_run))
        if result:
            print(json.dumps(result, indent=2))
    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
