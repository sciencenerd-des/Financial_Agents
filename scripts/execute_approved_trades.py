#!/usr/bin/env python3
"""
Trade Execution Loop - Closes the gap between approved workflows and paper trades
Monitors for APPROVED workflows, executes them as paper trades, records P&L
"""

import asyncio
import json
import sys
from datetime import datetime
from typing import Optional, Dict, Any
import httpx
import aiosqlite
from pathlib import Path

# Configuration
GATEWAY_URL = "http://localhost:8000"
DB_PATH = "data/trading.db"
STATE_FILE = "data/paper_trading_state.json"
TELEGRAM_BOT_TOKEN = None  # Will be loaded from env
TELEGRAM_CHAT_ID = "1824313419"

class TradeExecutionLoop:
    def __init__(self):
        self.gateway_url = GATEWAY_URL
        self.db_path = Path(DB_PATH)
        self.executed_trades = []
        
    async def get_approved_workflows(self) -> list:
        """Fetch workflows that have been approved but not yet executed"""
        async with httpx.AsyncClient() as client:
            # Get approved workflows
            resp = await client.get(f"{self.gateway_url}/v1/workflows?status=approved")
            resp.raise_for_status()
            data = resp.json()
            return data.get('workflows', [])
    
    async def is_already_executed(self, workflow_id: str) -> bool:
        """Check if this workflow was already executed"""
        if not self.db_path.exists():
            return False
            
        async with aiosqlite.connect(self.db_path) as conn:
            cursor = await conn.execute(
                "SELECT 1 FROM trades WHERE order_id = ?",
                (workflow_id,)
            )
            result = await cursor.fetchone()
            return result is not None
    
    def extract_trade_details(self, workflow: Dict) -> Optional[Dict]:
        """Extract trade details from workflow payload"""
        payload = workflow.get('payload', {})
        trade_plan = payload.get('trade_plan', {})
        
        if not trade_plan:
            return None
        
        return {
            'workflow_id': workflow['workflow_id'],
            'symbol': trade_plan.get('symbol', 'UNKNOWN'),
            'strategy': trade_plan.get('strategy', 'unknown'),
            'confidence': trade_plan.get('confidence', 0),
            'legs': trade_plan.get('legs', []),
            'max_loss': trade_plan.get('max_loss', 0),
            'expected_return': trade_plan.get('expected_return', 0),
            'correlation_id': workflow.get('correlation_id', '')
        }
    
    def simulate_entry_price(self, symbol: str) -> float:
        """Simulate entry price (in production, get from market)"""
        # Mock prices - in production fetch from broker
        prices = {
            'NIFTY': 22450.0,
            'BANKNIFTY': 47800.0,
            'FINNIFTY': 12300.0
        }
        return prices.get(symbol, 22000.0)
    
    async def execute_paper_trade(self, trade_details: Dict) -> Dict:
        """Execute a paper trade and record it"""
        workflow_id = trade_details['workflow_id']
        symbol = trade_details['symbol']
        strategy = trade_details['strategy']
        
        # Simulate entry
        entry_price = self.simulate_entry_price(symbol)
        quantity = 50  # 1 lot
        
        # Calculate margin required (approximate)
        margin = entry_price * quantity * 0.15  # 15% margin
        
        trade = {
            'order_id': workflow_id,
            'symbol': symbol,
            'strategy': strategy,
            'entry_price': entry_price,
            'quantity': quantity,
            'margin': margin,
            'status': 'OPEN',
            'entry_time': datetime.now().isoformat(),
            'confidence': trade_details['confidence'],
            'max_loss': trade_details['max_loss'],
            'expected_return': trade_details['expected_return']
        }
        
        # Record in database
        await self.record_trade(trade)
        
        return trade
    
    async def record_trade(self, trade: Dict):
        """Record trade in SQLite database"""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        
        async with aiosqlite.connect(self.db_path) as conn:
            # Create table if not exists
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id TEXT UNIQUE NOT NULL,
                    symbol TEXT NOT NULL,
                    strategy TEXT NOT NULL,
                    entry_price REAL NOT NULL,
                    exit_price REAL,
                    quantity INTEGER NOT NULL,
                    margin REAL,
                    entry_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    exit_time TIMESTAMP,
                    pnl REAL,
                    status TEXT DEFAULT 'OPEN',
                    confidence REAL,
                    max_loss REAL,
                    expected_return REAL
                )
            """)
            
            # Insert trade
            await conn.execute("""
                INSERT OR IGNORE INTO trades 
                (order_id, symbol, strategy, entry_price, quantity, margin, 
                 status, entry_time, confidence, max_loss, expected_return)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                trade['order_id'], trade['symbol'], trade['strategy'],
                trade['entry_price'], trade['quantity'], trade.get('margin', 0),
                trade['status'], trade['entry_time'], trade.get('confidence', 0),
                trade.get('max_loss', 0), trade.get('expected_return', 0)
            ))
            
            await conn.commit()
    
    def format_telegram_message(self, trade: Dict) -> str:
        """Format trade execution message for Telegram"""
        emoji = "🟢" if trade['confidence'] >= 0.85 else "🟡"
        
        msg = f"""{emoji} **Paper Trade Executed**

**Symbol:** {trade['symbol']}
**Strategy:** {trade['strategy']}
**Entry:** ₹{trade['entry_price']:,.2f}
**Quantity:** {trade['quantity']} (1 lot)
**Margin:** ₹{trade.get('margin', 0):,.2f}

**Confidence:** {trade.get('confidence', 0):.0%}
**Max Loss:** ₹{trade.get('max_loss', 0):,.2f}
**Expected Return:** ₹{trade.get('expected_return', 0):,.2f}

**Status:** OPEN (Paper Trading)
**Time:** {datetime.now().strftime('%H:%M:%S')}

_Order ID: {trade['order_id'][:8]}..._
"""
        return msg
    
    async def send_telegram_notification(self, message: str):
        """Send notification to Telegram"""
        if not TELEGRAM_BOT_TOKEN:
            print("⚠️  No Telegram bot token configured")
            print(f"Would send: {message[:100]}...")
            return
        
        async with httpx.AsyncClient() as client:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
            payload = {
                'chat_id': TELEGRAM_CHAT_ID,
                'text': message,
                'parse_mode': 'Markdown'
            }
            try:
                await client.post(url, json=payload)
            except Exception as e:
                print(f"❌ Failed to send Telegram: {e}")
    
    async def run(self, dry_run: bool = False):
        """Main execution loop"""
        print("🚀 Trade Execution Loop")
        print("=" * 50)
        print(f"Time: {datetime.now().isoformat()}")
        print(f"Mode: {'DRY RUN' if dry_run else 'LIVE'}")
        print()
        
        # Get approved workflows
        print("🔍 Checking for approved workflows...")
        workflows = await self.get_approved_workflows()
        
        if not workflows:
            print("   No approved workflows found.")
            return
        
        print(f"   Found {len(workflows)} approved workflow(s)")
        print()
        
        executed_count = 0
        skipped_count = 0
        
        for workflow in workflows:
            workflow_id = workflow['workflow_id']
            
            # Check if already executed
            if await self.is_already_executed(workflow_id):
                print(f"⏭️  {workflow_id[:8]}... Already executed, skipping")
                skipped_count += 1
                continue
            
            # Extract trade details
            trade_details = self.extract_trade_details(workflow)
            if not trade_details:
                print(f"⚠️  {workflow_id[:8]}... No trade details found, skipping")
                continue
            
            print(f"📊 {workflow_id[:8]}... {trade_details['symbol']} ({trade_details['strategy']})")
            print(f"   Confidence: {trade_details['confidence']:.0%}")
            
            if dry_run:
                print(f"   📝 DRY RUN: Would execute paper trade")
                executed_count += 1
            else:
                # Execute paper trade
                trade = await self.execute_paper_trade(trade_details)
                print(f"   ✅ Executed at ₹{trade['entry_price']:,.2f}")
                
                # Send notification
                message = self.format_telegram_message(trade)
                await self.send_telegram_notification(message)
                
                executed_count += 1
            
            print()
        
        # Summary
        print("=" * 50)
        print(f"📈 Summary: {executed_count} executed, {skipped_count} skipped")
        print()

def main():
    import argparse
    parser = argparse.ArgumentParser(description='Trade Execution Loop')
    parser.add_argument('--dry-run', action='store_true', help='Test without executing')
    parser.add_argument('--gateway', default=GATEWAY_URL, help='Gateway URL')
    
    args = parser.parse_args()
    
    # Load token from env if available
    import os
    global TELEGRAM_BOT_TOKEN
    TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
    
    loop = TradeExecutionLoop()
    loop.gateway_url = args.gateway
    
    try:
        asyncio.run(loop.run(dry_run=args.dry_run))
    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
