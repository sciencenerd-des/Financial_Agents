#!/usr/bin/env python3
"""
Paper Trading Auto-Approval Engine
Automatically approves high-confidence trades for paper trading

FIXED: Timeout issues - added proper timeout handling, retry logic, circuit breaker
"""

import asyncio
import json
import sys
import os
import time
from datetime import datetime
from typing import Optional, Dict, Any, Tuple
import httpx

# =============================================================================
# TIMEOUT CONFIGURATION
# =============================================================================
TIMEOUT_CONNECT = 10.0  # seconds to establish connection
TIMEOUT_READ = 30.0     # seconds to read response
MAX_RETRIES = 3         # maximum retry attempts
RETRY_BACKOFF_BASE = 1.0  # base seconds for exponential backoff
CIRCUIT_BREAKER_THRESHOLD = 3  # failures before circuit opens
MAX_TOTAL_RUNTIME = 55.0  # hard limit to stay under 60s cron timeout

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


class CircuitBreaker:
    """Simple circuit breaker to prevent hammering a failing service"""
    def __init__(self, threshold: int = CIRCUIT_BREAKER_THRESHOLD):
        self.failures = 0
        self.threshold = threshold
        self.is_open = False
    
    def record_success(self):
        self.failures = 0
        self.is_open = False
    
    def record_failure(self) -> bool:
        """Returns True if circuit is now open"""
        self.failures += 1
        if self.failures >= self.threshold:
            self.is_open = True
        return self.is_open
    
    def can_execute(self) -> bool:
        return not self.is_open


class PaperTradingEngine:
    def __init__(self, gateway_url: str = "http://localhost:8000"):
        self.gateway_url = gateway_url
        self.approved_trades = []
        self.circuit_breaker = CircuitBreaker()
        self.start_time = None
        
    def _log(self, message: str):
        """Log with timestamp for debugging"""
        elapsed = f"[{time.time() - self.start_time:.2f}s]" if self.start_time else "[0.00s]"
        print(f"{elapsed} {message}")
    
    def _check_runtime(self) -> bool:
        """Check if we're approaching the timeout limit"""
        if self.start_time and (time.time() - self.start_time) > MAX_TOTAL_RUNTIME:
            self._log("⚠️  Approaching timeout limit, exiting early")
            return False
        return True
    
    async def _http_get_with_retry(self, url: str) -> Tuple[bool, Any]:
        """
        Perform HTTP GET with retry logic and timeout handling
        Returns: (success, data_or_error)
        """
        timeout = httpx.Timeout(TIMEOUT_READ, connect=TIMEOUT_CONNECT)
        
        for attempt in range(MAX_RETRIES):
            if not self.circuit_breaker.can_execute():
                return False, "Circuit breaker is OPEN - skipping due to repeated failures"
            
            if not self._check_runtime():
                return False, "Runtime limit exceeded"
            
            try:
                self._log(f"  HTTP GET {url} (attempt {attempt + 1}/{MAX_RETRIES})")
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.get(url)
                    resp.raise_for_status()
                    self.circuit_breaker.record_success()
                    return True, resp.json()
                    
            except httpx.TimeoutException as e:
                self._log(f"  ⏱️  Timeout on attempt {attempt + 1}: {e}")
                if self.circuit_breaker.record_failure():
                    return False, f"Circuit breaker opened after {MAX_RETRIES} timeouts"
                    
            except httpx.ConnectError as e:
                self._log(f"  🔌 Connection error on attempt {attempt + 1}: {e}")
                if self.circuit_breaker.record_failure():
                    return False, f"Circuit breaker opened after {MAX_RETRIES} connection failures"
                    
            except httpx.HTTPStatusError as e:
                self._log(f"  ❌ HTTP error {e.response.status_code} on attempt {attempt + 1}")
                if e.response.status_code >= 500:  # Server errors are retryable
                    if self.circuit_breaker.record_failure():
                        return False, f"Circuit breaker opened after server errors"
                else:
                    return False, f"HTTP {e.response.status_code}: {e.response.text}"
                    
            except Exception as e:
                self._log(f"  💥 Unexpected error on attempt {attempt + 1}: {type(e).__name__}: {e}")
                if self.circuit_breaker.record_failure():
                    return False, f"Circuit breaker opened after errors"
            
            # Exponential backoff before retry
            if attempt < MAX_RETRIES - 1:
                wait_time = RETRY_BACKOFF_BASE * (2 ** attempt)
                self._log(f"  ⏳ Waiting {wait_time}s before retry...")
                await asyncio.sleep(wait_time)
        
        return False, f"Failed after {MAX_RETRIES} attempts"
    
    async def _http_post_with_retry(self, url: str, json_data: dict) -> Tuple[bool, Any]:
        """
        Perform HTTP POST with retry logic and timeout handling
        Returns: (success, data_or_error)
        """
        timeout = httpx.Timeout(TIMEOUT_READ, connect=TIMEOUT_CONNECT)
        
        for attempt in range(MAX_RETRIES):
            if not self.circuit_breaker.can_execute():
                return False, "Circuit breaker is OPEN - skipping due to repeated failures"
            
            if not self._check_runtime():
                return False, "Runtime limit exceeded"
            
            try:
                self._log(f"  HTTP POST {url} (attempt {attempt + 1}/{MAX_RETRIES})")
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(url, json=json_data)
                    resp.raise_for_status()
                    self.circuit_breaker.record_success()
                    return True, resp.json() if resp.content else {"status": "ok"}
                    
            except httpx.TimeoutException as e:
                self._log(f"  ⏱️  Timeout on attempt {attempt + 1}: {e}")
                if self.circuit_breaker.record_failure():
                    return False, f"Circuit breaker opened after {MAX_RETRIES} timeouts"
                    
            except httpx.ConnectError as e:
                self._log(f"  🔌 Connection error on attempt {attempt + 1}: {e}")
                if self.circuit_breaker.record_failure():
                    return False, f"Circuit breaker opened after {MAX_RETRIES} connection failures"
                    
            except httpx.HTTPStatusError as e:
                self._log(f"  ❌ HTTP error {e.response.status_code} on attempt {attempt + 1}")
                if e.response.status_code >= 500:  # Server errors are retryable
                    if self.circuit_breaker.record_failure():
                        return False, f"Circuit breaker opened after server errors"
                else:
                    return False, f"HTTP {e.response.status_code}: {e.response.text}"
                    
            except Exception as e:
                self._log(f"  💥 Unexpected error on attempt {attempt + 1}: {type(e).__name__}: {e}")
                if self.circuit_breaker.record_failure():
                    return False, f"Circuit breaker opened after errors"
            
            # Exponential backoff before retry
            if attempt < MAX_RETRIES - 1:
                wait_time = RETRY_BACKOFF_BASE * (2 ** attempt)
                self._log(f"  ⏳ Waiting {wait_time}s before retry...")
                await asyncio.sleep(wait_time)
        
        return False, f"Failed after {MAX_RETRIES} attempts"
    
    async def get_pending_workflows(self) -> Tuple[bool, list, str]:
        """
        Fetch workflows awaiting approval
        Returns: (success, workflows, message)
        """
        url = f"{self.gateway_url}/v1/workflows?status=awaiting_approval"
        success, data = await self._http_get_with_retry(url)
        
        if not success:
            return False, [], str(data)
        
        workflows = data.get('workflows', []) if isinstance(data, dict) else []
        return True, workflows, f"Retrieved {len(workflows)} workflows"
    
    def evaluate_trade(self, workflow: Dict) -> Tuple[bool, str]:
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
    
    async def approve_workflow(self, workflow_id: str) -> Tuple[bool, str]:
        """Approve a workflow for paper trading"""
        url = f"{self.gateway_url}/v1/workflows/{workflow_id}/approve"
        json_data = {
            'approved_by': 'auto_approval_engine',
            'reason': 'Auto-approved: Meets all criteria (confidence >= 85%, R:R >= 1.85)',
            'mode': 'paper'
        }
        
        success, result = await self._http_post_with_retry(url, json_data)
        
        if success:
            return True, "Approved successfully"
        else:
            return False, str(result)
    
    async def run(self, dry_run: bool = False) -> Optional[Dict[str, Any]]:
        """Main execution loop"""
        self.start_time = time.time()
        
        print("📊 Paper Trading Auto-Approval Engine")
        print("=" * 60)
        self._log(f"Time: {datetime.now().isoformat()}")
        self._log(f"Mode: {'DRY RUN' if dry_run else 'LIVE'}")
        self._log(f"Gateway: {self.gateway_url}")
        self._log(f"Min Confidence: {AUTO_APPROVAL_RULES['min_confidence']:.0%}")
        self._log(f"Min Risk:Reward: {AUTO_APPROVAL_RULES['min_risk_reward']}")
        self._log("")
        
        # Get pending workflows
        self._log("🔍 Fetching pending workflows...")
        success, workflows, message = await self.get_pending_workflows()
        
        if not success:
            self._log(f"❌ Failed to fetch workflows: {message}")
            return {
                'total': 0,
                'approved': 0,
                'rejected': 0,
                'approved_ids': [],
                'error': message,
                'runtime_seconds': round(time.time() - self.start_time, 2)
            }
        
        self._log(f"✅ {message}")
        
        # Early exit if no workflows
        if not workflows:
            runtime = time.time() - self.start_time
            self._log(f"⚡ No pending workflows - exiting early ({runtime:.2f}s)")
            return {
                'total': 0,
                'approved': 0,
                'rejected': 0,
                'approved_ids': [],
                'runtime_seconds': round(runtime, 2)
            }
        
        self._log(f"📋 Processing {len(workflows)} workflow(s)")
        self._log("")
        
        approved_count = 0
        rejected_count = 0
        
        for i, workflow in enumerate(workflows, 1):
            # Check runtime limit
            if not self._check_runtime():
                self._log("⏱️  Runtime limit reached, stopping processing")
                break
            
            workflow_id = workflow.get('workflow_id', 'unknown')
            payload = workflow.get('payload', {})
            trade_plan = payload.get('trade_plan', {})
            
            symbol = trade_plan.get('symbol', 'UNKNOWN')
            strategy = trade_plan.get('strategy', 'unknown')
            
            self._log(f"[{i}/{len(workflows)}] {workflow_id[:8]}... {symbol} ({strategy})")
            
            # Evaluate
            should_approve, reason = self.evaluate_trade(workflow)
            self._log(f"   {reason}")
            
            if should_approve:
                if dry_run:
                    self._log(f"   📝 DRY RUN: Would approve")
                    approved_count += 1
                else:
                    success, msg = await self.approve_workflow(workflow_id)
                    if success:
                        self._log(f"   ✅ Approved for paper trading")
                        approved_count += 1
                        self.approved_trades.append(workflow_id)
                    else:
                        self._log(f"   ❌ Failed to approve: {msg}")
            else:
                rejected_count += 1
                self._log(f"   ⏭️  Rejected (requires manual review)")
            
            self._log("")
        
        # Summary
        runtime = time.time() - self.start_time
        self._log("=" * 60)
        self._log(f"📈 Summary: {approved_count} approved, {rejected_count} rejected")
        self._log(f"   Total evaluated: {len(workflows)}")
        self._log(f"   Runtime: {runtime:.2f}s")
        self._log("")
        
        return {
            'total': len(workflows),
            'approved': approved_count,
            'rejected': rejected_count,
            'approved_ids': self.approved_trades,
            'runtime_seconds': round(runtime, 2)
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
            # Exit with error code if there was an error
            if result.get('error'):
                sys.exit(1)
    except Exception as e:
        elapsed = time.time() - (engine.start_time or time.time())
        print(f"❌ Fatal error after {elapsed:.2f}s: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
