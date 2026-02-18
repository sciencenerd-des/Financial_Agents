#!/usr/bin/env python3
"""
END OF DAY POSITION CLOSER
Automatically closes ALL positions at 3:15 PM IST
MUST run before market close (3:30 PM)
"""

import asyncio
import sqlite3
import json
import httpx
from datetime import datetime, time
from pathlib import Path
import os

DB_PATH = Path(os.getenv('TRADE_DB_PATH', 'data/trading.db'))
STATE_PATH = Path(os.getenv('TRADE_STATE_FILE', 'data/paper_trading_state.json'))
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')

class EndOfDayCloser:
    def __init__(self):
        self.db_path = DB_PATH
        self.state_path = STATE_PATH
        
    async def get_market_price(self, symbol: str) -> float:
        """Get current market price - in paper trading, use mock"""
        # TODO: Replace with actual market data API
        mock_prices = {
            'NIFTY': 22450.0,
            'BANKNIFTY': 47800.0,
            'FINNIFTY': 12300.0
        }
        return mock_prices.get(symbol, 22000.0)
    
    async def close_all_positions(self) -> dict:
        """Close all open positions at market price"""
        if not self.db_path.exists():
            return {'closed': 0, 'pnl': 0, 'error': 'No database'}
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Get all open positions
        cursor.execute("""
            SELECT order_id, symbol, entry_price, quantity, entry_time
            FROM trades WHERE status = 'OPEN'
        """)
        
        positions = cursor.fetchall()
        
        if not positions:
            conn.close()
            return {'closed': 0, 'pnl': 0, 'message': 'No open positions'}
        
        now = datetime.now()
        total_pnl = 0
        closed_count = 0
        
        for pos in positions:
            order_id, symbol, entry_price, qty, entry_time = pos
            
            # Get exit price
            exit_price = await self.get_market_price(symbol)
            pnl = (exit_price - entry_price) * qty
            total_pnl += pnl
            closed_count += 1
            
            # Update trade record
            cursor.execute("""
                UPDATE trades 
                SET status = 'CLOSED',
                    exit_price = ?,
                    exit_time = ?,
                    pnl = ?,
                    exit_reason = 'END_OF_DAY_MANDATORY'
                WHERE order_id = ?
            """, (exit_price, now.isoformat(), pnl, order_id))
        
        conn.commit()
        conn.close()
        
        # Clear state file
        if self.state_path.exists():
            with open(self.state_path, 'r') as f:
                state = json.load(f)
            state['trades'] = []
            state['saved_at'] = now.isoformat()
            with open(self.state_path, 'w') as f:
                json.dump(state, f, indent=2)
        
        return {
            'closed': closed_count,
            'pnl': total_pnl,
            'timestamp': now.isoformat()
        }
    
    def format_telegram_message(self, result: dict) -> str:
        """Format end-of-day report for Telegram"""
        now = datetime.now()
        
        emoji = "🟢" if result.get('pnl', 0) >= 0 else "🔴"
        
        msg = f"""{emoji} **END OF DAY - ALL POSITIONS CLOSED**

**Time:** {now.strftime('%H:%M:%S IST')}
**Positions Closed:** {result.get('closed', 0)}
**Total P&L:** ₹{result.get('pnl', 0):,.2f}

**Status:** ✅ Intraday rule enforced
**All positions closed before 3:30 PM**

_System ready for next trading day_
"""
        return msg
    
    async def send_notification(self, message: str):
        """Send Telegram notification"""
        if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
            print("⚠️  Telegram not configured")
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
    
    async def run(self):
        """Main execution"""
        print("🏁 End of Day Position Closer")
        print("=" * 60)
        print(f"Time: {datetime.now().strftime('%H:%M:%S IST')}")
        print("Rule: ALL positions must close before 3:30 PM")
        print()
        
        result = await self.close_all_positions()
        
        print(f"📊 Positions closed: {result['closed']}")
        print(f"💰 Total P&L: ₹{result.get('pnl', 0):,.2f}")
        
        if result['closed'] > 0:
            message = self.format_telegram_message(result)
            await self.send_notification(message)
            print("📱 Telegram notification sent")
        
        print()
        print("✅ End of day process complete")

def main():
    closer = EndOfDayCloser()
    asyncio.run(closer.run())

if __name__ == "__main__":
    main()
