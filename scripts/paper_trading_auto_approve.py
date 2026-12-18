#!/usr/bin/env python3
"""
Paper Trading Auto-Approval Engine
Automatically approves high-confidence trades for paper trading

ENHANCED: Integrated with candlestick pattern recognition and entry/exit locator

FIXED: Timeout issues - added proper timeout handling, retry logic, circuit breaker
"""

import asyncio
import json
import sys
import os
import time
from datetime import datetime
from typing import Optional, Dict, Any, Tuple, List
import httpx

# Add parent directory for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Import pattern recognition and entry/exit modules
try:
    from candlestick_patterns import CandlestickPatternDetector, PatternSignal, detect_latest_pattern
    from entry_exit_locator import EntryExitLocator, EntryPlan
    PATTERN_MODULES_AVAILABLE = True
except ImportError as e:
    print(f"⚠️ Pattern modules not available: {e}")
    PATTERN_MODULES_AVAILABLE = False

# Import screener for pattern scanning
try:
    from screener import run_screener_once
    SCREENER_AVAILABLE = True
except ImportError:
    SCREENER_AVAILABLE = False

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
    'min_confidence': 0.90,       # UPDATED: 90% confidence threshold (was 85%)
    'min_risk_reward': 1.85,      # UPDATED: R:R must be >= 1.85 (was 1.5)
    'max_position_size': 0.10,    # Max 10% of capital per trade
    'pattern_min_strength': 65,   # Minimum candlestick pattern strength (0-100)
    'pattern_enhanced_bonus': 5,  # Extra confidence points for pattern confirmation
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
    'blocked_symbols': [],         # Blacklist (empty = none)
    'intraday_scalp_strategies': [ # Strategies that benefit from pattern matching
        'short_straddle',
        'short_strangle',
        'scalp_calls',
        'scalp_puts',
        'vwap_bounce',
        'opening_range_breakout'
    ]
}

# Load from environment - NO FALLBACK for security (except in test mode)
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')
# Note: TELEGRAM_CHAT_ID will be validated at runtime, not import time

# API Key for gateway authentication
API_KEY = os.getenv('API_KEY', 'fa-secure-api-key-change-in-production')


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
        
        # Initialize pattern detection if available
        self.pattern_detector = CandlestickPatternDetector() if PATTERN_MODULES_AVAILABLE else None
        self.entry_locator = EntryExitLocator() if PATTERN_MODULES_AVAILABLE else None
        self.pattern_cache: Dict[str, Any] = {}  # Cache pattern results
        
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

    async def _fetch_pattern_signal(self, symbol: str) -> Optional[PatternSignal]:
        """Fetch latest candlestick pattern for symbol"""
        if not PATTERN_MODULES_AVAILABLE or not self.pattern_detector:
            return None
        
        try:
            # Map symbol to yfinance format
            symbol_map = {
                'NIFTY': '^NSEI',
                'BANKNIFTY': '^NSEBANK',
                'FINNIFTY': 'NIFTY_FIN_SERVICE.NS',
                '^NSEI': '^NSEI',
                '^NSEBANK': '^NSEBANK'
            }
            yf_symbol = symbol_map.get(symbol.upper(), symbol)
            
            # Fetch data using yfinance
            import yfinance as yf
            ticker = yf.Ticker(yf_symbol)
            df = ticker.history(period="1d", interval="5m")
            
            if df.empty or len(df) < 10:
                return None
            
            # Detect pattern
            pattern = self.pattern_detector.detect_latest(df)
            return pattern
            
        except Exception as e:
            self._log(f"   ⚠️ Pattern detection error for {symbol}: {e}")
            return None

    def _is_intraday_scalp_strategy(self, strategy: str) -> bool:
        """Check if strategy is one of the 6 intraday scalping strategies"""
        strategy_lower = strategy.lower()
        return any(s in strategy_lower for s in AUTO_APPROVAL_RULES['intraday_scalp_strategies'])

    async def _send_telegram_notification(self, message: str) -> bool:
        """Send notification to Telegram"""
        try:
            bot_token = os.getenv('TELEGRAM_BOT_TOKEN')
            chat_id = os.getenv('TELEGRAM_CHAT_ID') or os.getenv('TELEGRAM_USER_ID')

            if not bot_token or not chat_id:
                return False

            url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

            async with httpx.AsyncClient() as client:
                resp = await client.post(url, json={
                    "chat_id": chat_id,
                    "text": message,
                    "parse_mode": "Markdown"
                })
                return resp.status_code == 200

        except Exception as e:
            self._log(f"   ⚠️ Telegram notification failed: {e}")
            return False
    
    async def _http_get_with_retry(self, url: str) -> Tuple[bool, Any]:
        """
        Perform HTTP GET with retry logic and timeout handling
        Returns: (success, data_or_error)
        """
        timeout = httpx.Timeout(TIMEOUT_READ, connect=TIMEOUT_CONNECT)
        headers = {"X-API-Key": API_KEY}
        
        for attempt in range(MAX_RETRIES):
            if not self.circuit_breaker.can_execute():
                return False, "Circuit breaker is OPEN - skipping due to repeated failures"
            
            if not self._check_runtime():
                return False, "Runtime limit exceeded"
            
            try:
                self._log(f"  HTTP GET {url} (attempt {attempt + 1}/{MAX_RETRIES})")
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.get(url, headers=headers)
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
        headers = {"X-API-Key": API_KEY}
        
        for attempt in range(MAX_RETRIES):
            if not self.circuit_breaker.can_execute():
                return False, "Circuit breaker is OPEN - skipping due to repeated failures"
            
            if not self._check_runtime():
                return False, "Runtime limit exceeded"
            
            try:
                self._log(f"  HTTP POST {url} (attempt {attempt + 1}/{MAX_RETRIES})")
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(url, json=json_data, headers=headers)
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
    
    async def evaluate_trade(self, workflow: Dict) -> Tuple[bool, str, Optional[Dict]]:
        """
        Evaluate if trade should be auto-approved
        ENHANCED: Includes candlestick pattern matching for intraday strategies
        
        Returns: (should_approve, reason, pattern_data)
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
        entry_price = trade_plan.get('entry_price', 0)
        
        # Calculate risk/reward
        risk_reward = expected_return / max_loss if max_loss > 0 else 0
        
        # Check rules
        checks = []
        pattern_data = None
        
        # 1. Confidence check
        if confidence >= AUTO_APPROVAL_RULES['min_confidence']:
            checks.append(f"✓ Confidence: {confidence:.0%} >= {AUTO_APPROVAL_RULES['min_confidence']:.0%}")
        else:
            return False, f"✗ Confidence too low: {confidence:.0%} < {AUTO_APPROVAL_RULES['min_confidence']:.0%}", None
        
        # 2. Risk/Reward check
        if risk_reward >= AUTO_APPROVAL_RULES['min_risk_reward']:
            checks.append(f"✓ R:R: {risk_reward:.1f} >= {AUTO_APPROVAL_RULES['min_risk_reward']}")
        else:
            return False, f"✗ R:R too low: {risk_reward:.1f} < {AUTO_APPROVAL_RULES['min_risk_reward']}", None
        
        # 3. Strategy check
        allowed = any(s in strategy for s in AUTO_APPROVAL_RULES['allowed_strategies'])
        if allowed:
            checks.append(f"✓ Strategy allowed: {strategy}")
        else:
            return False, f"✗ Strategy not in whitelist: {strategy}", None
        
        # 4. Symbol check
        if symbol in AUTO_APPROVAL_RULES['blocked_symbols']:
            return False, f"✗ Symbol blocked: {symbol}", None
        
        # 5. ENHANCED: Pattern matching for intraday scalping strategies
        if self._is_intraday_scalp_strategy(strategy) and PATTERN_MODULES_AVAILABLE:
            self._log(f"   🔍 Checking pattern for {symbol} ({strategy})...")
            
            pattern = await self._fetch_pattern_signal(symbol)
            
            if pattern:
                pattern_strength = pattern.strength_score
                pattern_valid = pattern.validity == 'valid'
                
                pattern_data = {
                    'pattern_type': pattern.pattern.value,
                    'pattern_direction': pattern.direction.value,
                    'strength_score': pattern_strength,
                    'entry_price': pattern.entry_price,
                    'stop_loss': pattern.stop_loss,
                    'target_price': pattern.target_price,
                    'pattern_rr': pattern.risk_reward,
                    'context': {
                        'trend': pattern.context.get('trend', 'unknown'),
                        'volume_confirmed': pattern.context.get('volume_confirmed', False),
                        'near_support': pattern.context.get('near_support', False),
                        'near_resistance': pattern.context.get('near_resistance', False),
                        'atr': pattern.context.get('atr', 0)
                    }
                }
                
                if pattern_strength >= AUTO_APPROVAL_RULES['pattern_min_strength'] and pattern_valid:
                    checks.append(f"✓ Pattern: {pattern.pattern.value} (strength: {pattern_strength})")
                    
                    # Bonus confidence for pattern confirmation
                    confidence += AUTO_APPROVAL_RULES['pattern_enhanced_bonus'] / 100
                    checks.append(f"✓ Pattern bonus: +{AUTO_APPROVAL_RULES['pattern_enhanced_bonus']}% confidence")
                else:
                    checks.append(f"⚠ Pattern weak: {pattern.pattern.value} (strength: {pattern_strength}, validity: {pattern.validity})")
                    # Don't reject but flag as lower confidence
            else:
                checks.append("⚠ No pattern detected")
                # Don't reject - pattern is optional enhancement
        
        return True, " | ".join(checks), pattern_data
    
    async def approve_workflow(self, workflow_id: str, pattern_data: Optional[Dict] = None) -> Tuple[bool, str]:
        """Approve a workflow for paper trading
        
        CRITICAL FIX (BUG-01): Fetch approval_token from workflow record first,
        then send correct payload matching WorkflowApproveRequest contract:
        {approve: bool, approval_token: str, reason: Optional[str]}
        """
        # First, fetch the workflow to get the approval_token
        workflow_url = f"{self.gateway_url}/v1/workflows/{workflow_id}"
        success, workflow_data = await self._http_get_with_retry(workflow_url)
        
        if not success:
            return False, f"Failed to fetch workflow: {workflow_data}"
        
        # Extract approval_token from workflow data
        approval_token = workflow_data.get('approval_token') if isinstance(workflow_data, dict) else None
        if not approval_token:
            return False, "Workflow has no approval_token - may not be in AWAITING_APPROVAL state"
        
        # Build approval reason with pattern info if available
        base_reason = 'Auto-approved: Meets all criteria (confidence >= 90%, R:R >= 1.85)'
        if pattern_data:
            base_reason += f" | Pattern: {pattern_data['pattern_type']} (strength: {pattern_data['strength_score']})"
        
        # CORRECT PAYLOAD matching WorkflowApproveRequest contract
        json_data = {
            'approve': True,  # REQUIRED: bool
            'approval_token': approval_token,  # REQUIRED: str (UUID from workflow)
            'reason': base_reason  # OPTIONAL: str
        }
        
        url = f"{self.gateway_url}/v1/workflows/{workflow_id}/approve"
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
        print("🔥 ENHANCED: Candlestick Pattern Recognition Integrated")
        self._log(f"Time: {datetime.now().isoformat()}")
        self._log(f"Mode: {'DRY RUN' if dry_run else 'LIVE'}")
        self._log(f"Gateway: {self.gateway_url}")
        self._log(f"Min Confidence: {AUTO_APPROVAL_RULES['min_confidence']:.0%}")
        self._log(f"Min Risk:Reward: {AUTO_APPROVAL_RULES['min_risk_reward']}")
        self._log(f"Pattern Modules: {'✅ Available' if PATTERN_MODULES_AVAILABLE else '❌ Not Available'}")
        self._log(f"Pattern Min Strength: {AUTO_APPROVAL_RULES['pattern_min_strength']}/100")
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
        pattern_enhanced_count = 0
        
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
            
            # Evaluate (now async for pattern detection)
            should_approve, reason, pattern_data = await self.evaluate_trade(workflow)
            self._log(f"   {reason}")
            
            if should_approve:
                # Track pattern-enhanced approvals
                if pattern_data and pattern_data.get('strength_score', 0) >= AUTO_APPROVAL_RULES['pattern_min_strength']:
                    pattern_enhanced_count += 1
                
                if dry_run:
                    self._log(f"   📝 DRY RUN: Would approve")
                    approved_count += 1
                else:
                    success, msg = await self.approve_workflow(workflow_id, pattern_data)
                    if success:
                        self._log(f"   ✅ Approved for paper trading")
                        approved_count += 1
                        self.approved_trades.append(workflow_id)
                        
                        # Send Telegram notification with pattern info
                        await self._send_approval_notification(workflow, pattern_data)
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
        self._log(f"   Pattern-enhanced: {pattern_enhanced_count}")
        self._log(f"   Total evaluated: {len(workflows)}")
        self._log(f"   Runtime: {runtime:.2f}s")
        self._log("")
        
        return {
            'total': len(workflows),
            'approved': approved_count,
            'rejected': rejected_count,
            'pattern_enhanced': pattern_enhanced_count,
            'approved_ids': self.approved_trades,
            'runtime_seconds': round(runtime, 2)
        }

    async def _send_approval_notification(self, workflow: Dict, pattern_data: Optional[Dict]):
        """Send enhanced Telegram notification with pattern and entry/exit info"""
        try:
            payload = workflow.get('payload', {})
            trade_plan = payload.get('trade_plan', {})
            
            symbol = trade_plan.get('symbol', 'UNKNOWN')
            strategy = trade_plan.get('strategy', 'unknown')
            entry_price = trade_plan.get('entry_price', '-')
            stop_loss = trade_plan.get('stop_loss', '-')
            target = trade_plan.get('target', '-')
            rr = trade_plan.get('risk_reward', '-')
            
            # Build pattern section
            pattern_section = ""
            if pattern_data:
                trend_emoji = "📈" if pattern_data['pattern_direction'] in ['bullish', 'strong_bullish'] else "📉"
                volume_check = "✅" if pattern_data['context'].get('volume_confirmed') else "⚪"
                
                pattern_section = f"""
🕯️ **Pattern Detected:**
{trend_emoji} Type: {pattern_data['pattern_type'].replace('_', ' ').title()}
💪 Strength: {pattern_data['strength_score']}/100
{volume_check} Volume Confirmed: {pattern_data['context'].get('volume_confirmed', False)}
📊 Context: {pattern_data['context'].get('trend', 'unknown')}
"""
            
            # Build entry/exit section
            levels_section = ""
            if pattern_data:
                levels_section = f"""
🎯 **Pattern-Based Levels:**
• Entry: ₹{pattern_data['entry_price']}
• Stop: ₹{pattern_data['stop_loss']}
• Target: ₹{pattern_data['target_price']}
• R:R: 1:{pattern_data['pattern_rr']}
"""
            else:
                levels_section = f"""
🎯 **Trade Levels:**
• Entry: ₹{entry_price}
• Stop: ₹{stop_loss}
• Target: ₹{target}
• R:R: 1:{rr}
"""
            
            message = f"""
✅ **TRADE APPROVED - PAPER TRADING**

📋 **Strategy:** {strategy}
📊 **Symbol:** {symbol}
{pattern_section}
{levels_section}

⚡ Status: Auto-approved and queued for execution
⏱️ Approved at: {datetime.now().strftime('%H:%M:%S')}
"""
            
            await self._send_telegram_notification(message)
            
        except Exception as e:
            self._log(f"   ⚠️ Failed to send approval notification: {e}")


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Paper Trading Auto-Approval Engine')
    parser.add_argument('--dry-run', action='store_true', help='Test without approving')
    parser.add_argument('--gateway', default='http://localhost:8000', help='Gateway URL')
    parser.add_argument('--test-pattern', action='store_true', help='Test pattern detection on a symbol')
    parser.add_argument('--symbol', default='NIFTY', help='Symbol for pattern test')
    
    args = parser.parse_args()
    
    # Test pattern mode
    if args.test_pattern:
        print(f"🕯️ Testing pattern detection on {args.symbol}")
        print("=" * 60)
        
        if not PATTERN_MODULES_AVAILABLE:
            print("❌ Pattern modules not available")
            sys.exit(1)
        
        try:
            import yfinance as yf
            from candlestick_patterns import CandlestickPatternDetector
            from entry_exit_locator import EntryExitLocator
            
            # Map symbol
            symbol_map = {
                'NIFTY': '^NSEI',
                'BANKNIFTY': '^NSEBANK',
                'FINNIFTY': 'NIFTY_FIN_SERVICE.NS'
            }
            yf_symbol = symbol_map.get(args.symbol, args.symbol)
            
            # Fetch data
            ticker = yf.Ticker(yf_symbol)
            df = ticker.history(period="1d", interval="5m")
            
            if df.empty:
                print(f"❌ No data for {args.symbol}")
                sys.exit(1)
            
            # Detect patterns
            detector = CandlestickPatternDetector()
            locator = EntryExitLocator()
            
            signals = detector.detect_all_patterns(df)
            
            print(f"\n📊 Found {len(signals)} patterns in {args.symbol}")
            print("-" * 60)
            
            for signal in signals[:5]:
                print(f"\n{detector.get_pattern_description(signal.pattern)}")
                print(f"   Direction: {signal.direction.value}")
                print(f"   Strength: {signal.strength_score}/100")
                print(f"   Entry: ₹{signal.entry_price}")
                print(f"   Stop: ₹{signal.stop_loss}")
                print(f"   Target: ₹{signal.target_price}")
                print(f"   R:R: 1:{signal.risk_reward}")
                print(f"   Validity: {signal.validity}")
            
            # Calculate entry plan for best signal
            if signals:
                best = signals[0]
                entry = locator.calculate_entry(args.symbol, df, best)
                if entry:
                    print(f"\n🎯 Recommended Entry Plan:")
                    print(f"   Entry: ₹{entry.entry_price}")
                    print(f"   Stop: ₹{entry.stop_loss}")
                    print(f"   Target: ₹{entry.target_price}")
                    print(f"   Quantity: {entry.quantity}")
                    print(f"   Risk: ₹{entry.risk_per_trade:,.2f}")
                    print(f"   R:R: 1:{entry.risk_reward}")
            
            sys.exit(0)
            
        except Exception as e:
            print(f"❌ Error: {e}")
            import traceback
            traceback.print_exc()
            sys.exit(1)
    
    # Normal mode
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
