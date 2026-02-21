#!/usr/bin/env python3
"""
Trade Execution Loop - Closes the gap between approved workflows and paper trades
Monitors for APPROVED workflows, executes them as paper trades, records P&L

SECURITY FIXES APPLIED:
- Telegram chat ID from environment variable
- Rate limiting added
- Input validation on all trade parameters
- No hardcoded prices (fetch from mock or real source)

TIMEOUT FIXES APPLIED:
- 10s timeout on all httpx calls with retry
- 5s timeout on database operations
- Non-blocking Telegram notifications
- Fast-path exit when no workflows (<5s)
- Circuit breaker: Gateway fails 2x skips rest of run
- Execution deadline: abort if running >45s
"""

import asyncio
import json
import sys
import os
import time
import re
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any, List
import httpx
from pathlib import Path

# Load environment variables from .env file
from dotenv import load_dotenv
load_dotenv()

# Import unified trade manager + shared risk modules
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)
sys.path.insert(0, PROJECT_ROOT)

from unified_trade_manager import UnifiedTradeManager, Trade
from shared.crypto_risk_manager import CryptoRiskManager

# Configuration - SECURE: Load from environment (define BEFORE validate_environment)
GATEWAY_URL = os.getenv('GATEWAY_URL', 'http://localhost:8000')
DB_PATH = os.getenv('TRADE_DB_PATH', 'data/trading.db')
STATE_FILE = os.getenv('TRADE_STATE_FILE', 'data/paper_trading_state.json')
API_KEY = os.getenv('API_KEY', 'fa-secure-api-key-change-in-production')


def _read_env_trimmed(name: str) -> Optional[str]:
    """Read env var and normalize blank values to None."""
    value = os.getenv(name)
    if value is None:
        return None
    value = value.strip()
    return value or None


def _resolve_telegram_chat_target() -> Optional[str]:
    """Prefer TELEGRAM_CHAT_ID, with TELEGRAM_USER_ID as legacy fallback."""
    return _read_env_trimmed('TELEGRAM_CHAT_ID') or _read_env_trimmed('TELEGRAM_USER_ID')


def _strip_markdown_markers(text: str) -> str:
    """Best-effort Markdown marker cleanup for Telegram plain-text fallback."""
    cleaned = text.replace("**", "")
    cleaned = re.sub(r"`([^`]*)`", r"\1", cleaned)
    cleaned = re.sub(r"_([^_]*)_", r"\1", cleaned)
    cleaned = re.sub(r"\[(.*?)\]\((.*?)\)", r"\1 (\2)", cleaned)
    return cleaned.strip()


TELEGRAM_BOT_TOKEN = _read_env_trimmed('TELEGRAM_BOT_TOKEN')
TELEGRAM_CHAT_TARGET = _resolve_telegram_chat_target()


def validate_environment_soft():
    """
    Soft environment validation for cron reliability.
    Do NOT fail at import-time for optional integrations (Telegram, custom gateway URL).
    """
    if not os.getenv('GATEWAY_URL'):
        print(f"ℹ️  GATEWAY_URL not set; using default: {GATEWAY_URL}")

    if not TELEGRAM_BOT_TOKEN:
        print("ℹ️  TELEGRAM_BOT_TOKEN not set; execution will continue without notifications")
    elif not TELEGRAM_CHAT_TARGET:
        print("ℹ️  Telegram target missing (TELEGRAM_CHAT_ID/TELEGRAM_USER_ID); notifications disabled")


# Soft validation only (non-fatal)
validate_environment_soft()

# Rate limiting
MIN_EXECUTION_INTERVAL = timedelta(seconds=5)  # Max 1 trade per 5 seconds
MAX_TRADES_PER_RUN = 5  # Reduced from 10 to prevent timeouts

# Timeout settings
HTTP_TIMEOUT = 10.0  # 10s for all HTTP calls
DB_TIMEOUT = 5.0     # 5s for database operations
MAX_EXECUTION_TIME = 45.0  # Abort if running >45s
MAX_GATEWAY_FAILURES = 2   # Circuit breaker threshold

# Circuit breaker state
_gateway_failures = 0
_start_time = None


def check_deadline():
    """Check if we've exceeded execution deadline"""
    if _start_time and (time.time() - _start_time) > MAX_EXECUTION_TIME:
        raise TimeoutError(f"Execution deadline exceeded ({MAX_EXECUTION_TIME}s)")


async def httpx_get_with_retry(url: str, max_retries: int = 2) -> httpx.Response:
    """Make HTTP GET with 10s timeout and retry logic"""
    global _gateway_failures
    headers = {"X-API-Key": API_KEY}
    
    for attempt in range(max_retries + 1):
        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
                resp = await client.get(url, headers=headers)
                # Reset failure counter on success
                if _gateway_failures > 0:
                    _gateway_failures = 0
                return resp
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            _gateway_failures += 1
            if _gateway_failures >= MAX_GATEWAY_FAILURES:
                raise ConnectionError(f"Gateway circuit breaker triggered after {MAX_GATEWAY_FAILURES} failures")
            if attempt < max_retries:
                wait = 0.5 * (2 ** attempt)  # Exponential backoff: 0.5s, 1s
                print(f"   ⚠️  Request timeout, retrying in {wait}s... ({attempt + 1}/{max_retries})")
                await asyncio.sleep(wait)
            else:
                raise
        except Exception:
            _gateway_failures += 1
            if _gateway_failures >= MAX_GATEWAY_FAILURES:
                raise ConnectionError(f"Gateway circuit breaker triggered after {MAX_GATEWAY_FAILURES} failures")
            raise


async def httpx_post_with_retry(url: str, json_data: Dict, max_retries: int = 1) -> httpx.Response:
    """Make HTTP POST with 10s timeout and retry logic"""
    global _gateway_failures
    headers = {"X-API-Key": API_KEY}
    
    for attempt in range(max_retries + 1):
        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
                resp = await client.post(url, json=json_data, headers=headers)
                return resp
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            if attempt < max_retries:
                wait = 0.5
                await asyncio.sleep(wait)
            else:
                raise
        except Exception:
            raise


class TradeExecutionLoop:
    def __init__(self):
        self.gateway_url = GATEWAY_URL
        self.db_path = Path(DB_PATH)
        self.executed_trades = []
        self.last_execution = datetime.min
        self.execution_count = 0
        # Initialize unified trade manager for data sync
        self.trade_manager = UnifiedTradeManager(
            db_path=str(DB_PATH),
            state_path=STATE_FILE
        )
        self.crypto_risk = CryptoRiskManager()
        self.base_capital = float(os.getenv('PAPER_CAPITAL', '100000'))
        
    async def _rate_limit(self):
        """Enforce minimum time between executions - non-blocking with short waits"""
        elapsed = datetime.now() - self.last_execution
        if elapsed < MIN_EXECUTION_INTERVAL:
            wait = min((MIN_EXECUTION_INTERVAL - elapsed).total_seconds(), 3.0)  # Cap at 3s
            if wait > 0:
                print(f"⏳ Rate limiting: waiting {wait:.1f}s...")
                await asyncio.sleep(wait)
        self.last_execution = datetime.now()
    
    async def get_approved_workflows(self) -> list:
        """Fetch workflows that have been approved but not yet executed - with timeout and retry"""
        check_deadline()
        
        try:
            resp = await asyncio.wait_for(
                httpx_get_with_retry(f"{self.gateway_url}/v1/workflows?status=approved"),
                timeout=HTTP_TIMEOUT + 2  # Slightly longer than HTTP timeout to allow retries
            )
            resp.raise_for_status()
            data = resp.json()
            all_workflows = data.get('workflows', [])
            
            # Filter to only recent workflows (last 24 hours) to avoid stale workflows
            cutoff_time = datetime.now(timezone.utc) - timedelta(hours=24)
            recent_workflows = [
                w for w in all_workflows 
                if datetime.fromisoformat(w.get('created_at', '2000-01-01').replace('Z', '+00:00')) > cutoff_time
            ]
            
            # Log if we're filtering out old workflows
            stale_count = len(all_workflows) - len(recent_workflows)
            if stale_count > 0:
                print(f"   ⚠️  Filtered out {stale_count} stale workflow(s) (>24h old)")
            
            return recent_workflows
        except asyncio.TimeoutError:
            raise ConnectionError(f"Timeout fetching workflows after {HTTP_TIMEOUT}s")
    
    async def is_already_executed(self, workflow_id: str) -> bool:
        """Check if this workflow was already executed using unified manager - with timeout"""
        check_deadline()
        
        try:
            # Use asyncio.wait_for to add timeout to database operations
            open_trades = await asyncio.wait_for(
                asyncio.to_thread(self.trade_manager.get_open_trades),
                timeout=DB_TIMEOUT
            )
            closed_trades = await asyncio.wait_for(
                asyncio.to_thread(self.trade_manager.get_closed_trades),
                timeout=DB_TIMEOUT
            )
            
            all_trades = open_trades + closed_trades
            for trade in all_trades:
                if trade.id == workflow_id:
                    return True
            return False
        except asyncio.TimeoutError:
            print(f"   ⚠️  Database timeout checking workflow {workflow_id[:8]}...")
            return True  # Assume executed to prevent double execution on timeout
    
    async def _portfolio_risk_snapshot(self) -> Dict[str, Any]:
        """Compute coarse daily/weekly P&L and open risk state for guardrails."""
        try:
            all_trades = await asyncio.wait_for(
                asyncio.to_thread(self.trade_manager.get_all_trades, 200, 0),
                timeout=DB_TIMEOUT,
            )
        except Exception:
            all_trades = []

        now = datetime.now(timezone.utc)
        today = now.date()
        week_ago = now - timedelta(days=7)

        daily_pnl = 0.0
        weekly_pnl = 0.0
        open_positions: List[Dict[str, Any]] = []

        for t in all_trades:
            if t.status == 'CLOSED' and t.pnl is not None and t.exit_time:
                exit_time = t.exit_time
                if exit_time.tzinfo is None:
                    exit_time = exit_time.replace(tzinfo=timezone.utc)
                if exit_time.date() == today:
                    daily_pnl += float(t.pnl)
                if exit_time >= week_ago:
                    weekly_pnl += float(t.pnl)

            if t.status == 'OPEN':
                open_positions.append({
                    'symbol': str(t.symbol).upper(),
                    'side': 'LONG',  # current state schema has no short side
                    'risk_pct': 0.5 if str(t.symbol).upper() in {'BTCUSDT', 'ETHUSDT'} else 0.25,
                })

        daily_pnl_pct = (daily_pnl / self.base_capital) * 100 if self.base_capital > 0 else 0.0
        weekly_pnl_pct = (weekly_pnl / self.base_capital) * 100 if self.base_capital > 0 else 0.0

        return {
            'daily_pnl_pct': daily_pnl_pct,
            'weekly_pnl_pct': weekly_pnl_pct,
            'open_positions': open_positions,
        }

    async def _crypto_pretrade_gate(self, trade_details: Dict[str, Any]) -> tuple[bool, str, Dict[str, Any]]:
        """Apply crypto-specific risk/security guardrails before execution."""
        snapshot = await self._portfolio_risk_snapshot()

        ok, reason, action, ticker = await self.crypto_risk.validate_new_trade(
            trade_details=trade_details,
            open_positions=snapshot['open_positions'],
            daily_pnl_pct=float(snapshot['daily_pnl_pct']),
            weekly_pnl_pct=float(snapshot['weekly_pnl_pct']),
        )

        return ok, reason, {
            'action': action,
            'ticker': ticker,
            'snapshot': snapshot,
        }

    def extract_trade_details(self, workflow: Dict) -> Optional[Dict]:
        """Extract trade details from workflow payload with validation"""
        check_deadline()
        
        payload = workflow.get('payload', {})
        trade_plan = payload.get('trade_plan', {})
        
        if not trade_plan:
            return None
        
        symbol = str(trade_plan.get('symbol', '')).upper().strip()
        strategy = trade_plan.get('strategy', 'unknown')
        confidence = trade_plan.get('confidence', 0)

        # Determine asset class (options default, crypto when symbol matches crypto universe)
        asset_class = str(trade_plan.get('asset_class', '')).lower().strip()
        if not asset_class:
            asset_class = 'crypto' if self.crypto_risk.is_crypto_symbol(symbol) else 'options'

        if asset_class == 'options':
            valid_symbols = ['NIFTY', 'BANKNIFTY', 'FINNIFTY']
            if symbol not in valid_symbols:
                print(f"⚠️  Invalid options symbol: {symbol}")
                return None
        elif asset_class == 'crypto':
            if not self.crypto_risk.is_crypto_symbol(symbol):
                print(f"⚠️  Invalid crypto symbol: {symbol}")
                return None
        else:
            print(f"⚠️  Unsupported asset_class: {asset_class}")
            return None

        # Validate confidence
        if not (0 <= confidence <= 1):
            print(f"⚠️  Invalid confidence: {confidence}")
            return None

        return {
            'workflow_id': workflow['workflow_id'],
            'symbol': symbol,
            'strategy': strategy,
            'asset_class': asset_class,
            'confidence': confidence,
            'side': str(trade_plan.get('side', 'LONG')).upper(),
            'layer': str(trade_plan.get('layer', '')).lower(),
            'timeframe': str(trade_plan.get('timeframe', '')).lower(),
            'legs': trade_plan.get('legs', []),
            'max_loss': float(trade_plan.get('max_loss', 0) or 0),
            'expected_return': float(trade_plan.get('expected_return', 0) or 0),
            'stop_loss_pct': float(trade_plan.get('stop_loss_pct', 0) or 0),
            'correlation_id': workflow.get('correlation_id', '')
        }
    
    async def fetch_market_price(self, symbol: str, asset_class: str = 'options') -> Optional[float]:
        """Fetch live market price for options or crypto."""
        check_deadline()

        if asset_class == 'crypto':
            ticker = await self.crypto_risk.fetch_binance_ticker(symbol)
            if ticker and ticker.get('last'):
                print(f"   📊 Binance: {symbol} = ${float(ticker['last']):,.4f}")
                return float(ticker['last'])

            # yfinance fallback for crypto tickers like BTCUSDT -> BTC-USD
            yf_price = await self._fetch_yfinance_price(symbol)
            if yf_price:
                return yf_price

            raise RuntimeError(
                f"All crypto price sources unavailable for {symbol} — cannot execute trade safely."
            )

        # Options path
        groww_price = await self._fetch_groww_price(symbol)
        if groww_price:
            return groww_price

        yf_price = await self._fetch_yfinance_price(symbol)
        if yf_price:
            return yf_price

        raise RuntimeError(
            f"All price sources unavailable for {symbol} — cannot execute trade safely. "
            "Check Groww API credentials (GROWW_API_KEY, GROWW_ACCESS_TOKEN) "
            "and yfinance connectivity before retrying."
        )
    
    async def _fetch_groww_price(self, symbol: str) -> Optional[float]:
        """Fetch live price from Groww API"""
        api_key = os.getenv('GROWW_API_KEY')
        access_token = os.getenv('GROWW_ACCESS_TOKEN')
        
        if not api_key or not access_token:
            print(f"   ℹ️  Groww API credentials not configured, skipping")
            return None
        
        # Map symbol to Groww instrument format
        # NIFTY -> NSE_INDEX|Nifty 50, BANKNIFTY -> NSE_INDEX|Nifty Bank, etc.
        symbol_mapping = {
            'NIFTY': 'NSE_INDEX|Nifty 50',
            'BANKNIFTY': 'NSE_INDEX|Nifty Bank',
            'FINNIFTY': 'NSE_INDEX|Nifty Financial Services',
            'NIFTY50': 'NSE_INDEX|Nifty 50',
            'BANKNIFTY': 'NSE_INDEX|Nifty Bank'
        }
        
        instrument = symbol_mapping.get(symbol, symbol)
        
        try:
            url = "https://api.groww.in/v1/api/stocks_data/v1/tr_live_prices/exchange/NSE/segment/CASH/latest"
            headers = {
                'Authorization': f'Bearer {access_token}',
                'X-API-Key': api_key,
                'Content-Type': 'application/json'
            }
            params = {
                'symbol': instrument
            }
            
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
                resp = await client.get(url, headers=headers, params=params)
                
                if resp.status_code == 200:
                    data = resp.json()
                    last_price = data.get('close') or data.get('ltp') or data.get('last_price')
                    if last_price:
                        print(f"   📊 Groww API: {symbol} = ₹{float(last_price):,.2f}")
                        return float(last_price)
                elif resp.status_code == 401:
                    print(f"   ⚠️  Groww API: Authentication failed (401)")
                else:
                    print(f"   ⚠️  Groww API: HTTP {resp.status_code}")
                    
        except httpx.TimeoutException:
            print(f"   ⚠️  Groww API: Request timeout")
        except Exception as e:
            print(f"   ⚠️  Groww API: {e}")
        
        return None
    
    async def _fetch_yfinance_price(self, symbol: str) -> Optional[float]:
        """Fetch live price from Yahoo Finance as fallback"""
        try:
            # Map to Yahoo Finance symbols
            yf_mapping = {
                'NIFTY': '^NSEI',
                'BANKNIFTY': '^NSEBANK',
                'FINNIFTY': 'NIFTY_FIN.NS',
            }
            if symbol.endswith('USDT'):
                # BTCUSDT -> BTC-USD, ETHUSDT -> ETH-USD
                yf_symbol = f"{symbol[:-4]}-USD"
            else:
                yf_symbol = yf_mapping.get(symbol, symbol)
            
            import yfinance as yf
            ticker = yf.Ticker(yf_symbol)
            
            # Get the most recent price
            hist = ticker.history(period="1d", interval="1m")
            if not hist.empty:
                last_price = hist['Close'].iloc[-1]
                print(f"   📊 yfinance: {symbol} = ₹{float(last_price):,.2f}")
                return float(last_price)
                
        except ImportError:
            print(f"   ℹ️  yfinance not installed, skipping fallback")
        except Exception as e:
            print(f"   ⚠️  yfinance: {e}")
        
        return None
    
    async def execute_paper_trade(self, trade_details: Dict) -> Dict:
        """Execute a paper trade and record it - with deadline check"""
        check_deadline()

        workflow_id = trade_details['workflow_id']
        symbol = trade_details['symbol']
        strategy = trade_details['strategy']
        asset_class = trade_details.get('asset_class', 'options')

        # Fetch entry price from market
        entry_price = await self.fetch_market_price(symbol, asset_class=asset_class)
        if entry_price is None:
            raise ValueError(f"Could not determine entry price for {symbol}")

        max_loss = float(trade_details.get('max_loss', 0) or 0)
        expected_return = float(trade_details.get('expected_return', 0) or 0)
        risk_reward = expected_return / max_loss if max_loss > 0 else 0

        if asset_class == 'crypto':
            layer = self.crypto_risk.infer_layer(trade_details)
            is_alt = symbol not in self.crypto_risk.MAJORS
            risk_pct = self.crypto_risk.risk_pct(layer=layer, is_alt=is_alt)

            # sizing by risk budget; fallback to small notional slice when max_loss unavailable
            risk_budget = self.base_capital * (risk_pct / 100.0)
            if max_loss > 0:
                quantity = max(0.0001, round(risk_budget / max_loss, 6))
            else:
                quantity = max(0.0001, round((risk_budget / max(entry_price, 1e-9)), 6))

            margin = entry_price * quantity
        else:
            quantity = 50  # 1 lot for options flow
            margin = entry_price * quantity * 0.15  # 15% margin approx

        check_deadline()  # Check again before database operations

        trade = {
            'order_id': workflow_id,
            'symbol': symbol,
            'strategy': strategy,
            'asset_class': asset_class,
            'side': trade_details.get('side', 'LONG'),
            'entry_price': entry_price,
            'quantity': quantity,
            'margin': margin,
            'status': 'OPEN',
            'entry_time': datetime.now().isoformat(),
            'confidence': trade_details['confidence'],
            'max_loss': max_loss,
            'expected_return': expected_return,
            'risk_reward': risk_reward,
            'source': 'paper_trade'
        }

        # Record in database
        await self.record_trade(trade)

        return trade
    
    async def record_trade(self, trade: Dict):
        """Record trade using unified manager (syncs to both DB and JSON) - with timeout"""
        check_deadline()
        
        # Convert dict to Trade object
        trade_obj = Trade(
            id=trade['order_id'],
            symbol=trade['symbol'],
            strategy=trade['strategy'],
            entry_price=trade['entry_price'],
            quantity=trade['quantity'],
            status='OPEN',
            entry_time=datetime.fromisoformat(trade['entry_time']) if isinstance(trade['entry_time'], str) else trade['entry_time'],
            confidence=trade.get('confidence'),
            max_loss=trade.get('max_loss'),
            expected_return=trade.get('expected_return'),
            margin=trade.get('margin')
        )
        
        # Use unified manager to add to both stores with timeout
        try:
            success = await asyncio.wait_for(
                asyncio.to_thread(self.trade_manager.add_trade, trade_obj),
                timeout=DB_TIMEOUT
            )
            if success:
                print(f"   💾 Trade recorded in both DB and JSON")
            else:
                print(f"   ⚠️  Failed to record trade")
        except asyncio.TimeoutError:
            print(f"   ⚠️  Database timeout recording trade")
    
    def format_telegram_message(self, trade: Dict) -> str:
        """Format trade execution message for Telegram"""
        # Determine emoji based on confidence and R:R
        rr = trade.get('risk_reward', 0)
        conf = trade.get('confidence', 0)
        
        if conf >= 0.90 and rr >= 1.85:
            emoji = "🟢"  # High quality
        elif conf >= 0.85 and rr >= 1.5:
            emoji = "🟡"  # Medium quality
        else:
            emoji = "🟠"  # Lower quality
        
        msg = f"""{emoji} **Paper Trade Executed**

**Symbol:** {trade['symbol']}
**Asset Class:** {trade.get('asset_class', 'options')}
**Strategy:** {trade['strategy']}
**Entry:** {('$' if trade.get('asset_class') == 'crypto' else '₹')}{trade['entry_price']:,.4f}
**Quantity:** {trade['quantity']}
**Margin:** {('$' if trade.get('asset_class') == 'crypto' else '₹')}{trade.get('margin', 0):,.4f}

**Confidence:** {trade.get('confidence', 0):.0%}
**Risk:Reward:** {rr:.2f}
**Max Loss:** ₹{trade.get('max_loss', 0):,.2f}
**Expected Return:** ₹{trade.get('expected_return', 0):,.2f}

**Status:** OPEN (Paper Trading)
**Time:** {datetime.now().strftime('%H:%M:%S')}

_Order ID: {trade['order_id'][:8]}..._
"""
        return msg
    
    async def send_telegram_notification(self, message: str):
        """Send notification to Telegram - non-blocking with timeout"""
        if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_TARGET:
            print("⚠️  Telegram not configured - set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID/TELEGRAM_USER_ID")
            print(f"Would send: {message[:100]}...")
            return
        
        # Fire and forget - don't block execution
        try:
            asyncio.create_task(self._send_telegram_async(message))
        except Exception as e:
            print(f"   ⚠️  Telegram scheduling failed (non-critical): {e}")
    
    async def _send_telegram_async(self, message: str):
        """Async Telegram send with short timeout - runs in background"""
        try:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
            payload = {
                'chat_id': TELEGRAM_CHAT_TARGET,
                'text': message,
                'parse_mode': 'Markdown'
            }
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(url, json=payload)
                if resp.status_code == 400:
                    fallback_payload = {
                        'chat_id': TELEGRAM_CHAT_TARGET,
                        'text': _strip_markdown_markers(message)
                    }
                    fallback_resp = await client.post(url, json=fallback_payload)
                    if fallback_resp.status_code != 200:
                        print(
                            f"   ⚠️  Telegram fallback failed (non-critical): "
                            f"{fallback_resp.status_code} {fallback_resp.text[:140]}"
                        )
                elif resp.status_code != 200:
                    print(f"   ⚠️  Telegram notification failed (non-critical): {resp.status_code} {resp.text[:140]}")
        except Exception as e:
            print(f"   ⚠️  Telegram notification failed (non-critical): {e}")
    
    async def run(self, dry_run: bool = False):
        """Main execution loop with rate limiting and timeouts"""
        global _start_time, _gateway_failures
        _start_time = time.time()
        _gateway_failures = 0
        
        print("🚀 Trade Execution Loop")
        print("=" * 60)
        print(f"Time: {datetime.now().isoformat()}")
        print(f"Mode: {'DRY RUN' if dry_run else 'LIVE'}")
        print(f"Rate Limit: 1 trade per {MIN_EXECUTION_INTERVAL.seconds}s")
        print(f"Max per run: {MAX_TRADES_PER_RUN}")
        print(f"HTTP Timeout: {HTTP_TIMEOUT}s | DB Timeout: {DB_TIMEOUT}s | Deadline: {MAX_EXECUTION_TIME}s")
        print()
        
        # Get approved workflows
        print("🔍 Checking for approved workflows...")
        workflows = []
        try:
            workflows = await self.get_approved_workflows()
        except ConnectionError as e:
            print(f"⛔ {e}")
            print("   Skipping rest of run due to Gateway failures")
            return
        except Exception as e:
            print(f"❌ Error fetching workflows: {e}")
            return
        
        # Fast-path: exit quickly if no workflows
        if not workflows:
            elapsed = time.time() - _start_time
            print(f"   No approved workflows found. (took {elapsed:.2f}s)")
            return
        
        print(f"   Found {len(workflows)} approved workflow(s)")
        print()
        
        executed_count = 0
        skipped_count = 0
        error_count = 0
        
        for workflow in workflows:
            # Check deadline before processing each workflow
            try:
                check_deadline()
            except TimeoutError as e:
                print(f"⏰ {e} - aborting remaining workflows")
                break
            
            # Rate limit check
            if executed_count >= MAX_TRADES_PER_RUN:
                print(f"⛔ Reached max trades per run ({MAX_TRADES_PER_RUN})")
                break
            
            workflow_id = workflow.get('workflow_id', 'unknown')
            
            # Check if already executed
            try:
                if await self.is_already_executed(workflow_id):
                    print(f"⏭️  {workflow_id[:8]}... Already executed, skipping")
                    skipped_count += 1
                    continue
            except Exception as e:
                print(f"⚠️  {workflow_id[:8]}... Error checking execution status: {e}")
                continue
            
            # Extract trade details
            trade_details = self.extract_trade_details(workflow)
            if not trade_details:
                print(f"⚠️  {workflow_id[:8]}... No valid trade details, skipping")
                skipped_count += 1
                continue
            
            print(f"📊 {workflow_id[:8]}... {trade_details['symbol']} ({trade_details['strategy']})")
            print(f"   Asset: {trade_details.get('asset_class', 'options')} | Confidence: {trade_details['confidence']:.0%}")
            print(f"   R:R: {trade_details.get('expected_return', 0) / trade_details.get('max_loss', 1):.2f}")

            if trade_details.get('asset_class') == 'crypto':
                allowed, reason, gate_meta = await self._crypto_pretrade_gate(trade_details)
                action = gate_meta.get('action')
                if not allowed:
                    print(f"   🛡️  Crypto guardrail blocked entry: {reason}")
                    skipped_count += 1
                    continue
                if action and action.name != 'normal':
                    print(f"   🛡️  Crypto throttle active: {action.name} (size x{action.reduce_size_pct:.2f})")

            # Apply rate limiting
            await self._rate_limit()
            
            if dry_run:
                print(f"   📝 DRY RUN: Would execute paper trade")
                executed_count += 1
            else:
                try:
                    # Execute paper trade
                    trade = await self.execute_paper_trade(trade_details)
                    print(f"   ✅ Executed at ₹{trade['entry_price']:,.2f}")
                    
                    # Send notification (non-blocking)
                    message = self.format_telegram_message(trade)
                    await self.send_telegram_notification(message)
                    
                    executed_count += 1
                except TimeoutError as e:
                    print(f"   ⏰ Deadline exceeded: {e}")
                    error_count += 1
                    break
                except Exception as e:
                    print(f"   ❌ Execution failed: {e}")
                    error_count += 1
            
            print()
        
        # Summary
        total_elapsed = time.time() - _start_time
        print("=" * 60)
        print(f"📈 Summary: {executed_count} executed, {skipped_count} skipped, {error_count} errors")
        print(f"⏱️  Total time: {total_elapsed:.2f}s")
        print()

def main():
    import argparse
    parser = argparse.ArgumentParser(description='Trade Execution Loop')
    parser.add_argument('--dry-run', action='store_true', help='Test without executing')
    parser.add_argument('--gateway', default=GATEWAY_URL, help='Gateway URL')
    
    args = parser.parse_args()
    
    # Telegram is optional for cron reliability; notifications are best-effort
    
    loop = TradeExecutionLoop()
    loop.gateway_url = args.gateway
    
    try:
        asyncio.run(loop.run(dry_run=args.dry_run))
    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
