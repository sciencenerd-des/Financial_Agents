#!/usr/bin/env python3
"""
END OF DAY POSITION CLOSER
Automatically closes ALL positions at 3:15 PM IST
MUST run before market close (3:30 PM)
Uses UnifiedTradeManager for data synchronization
"""

import asyncio
import json
import httpx
from datetime import datetime, time
from pathlib import Path
import os
import sys

try:
    import yfinance as yf
except ImportError:
    yf = None

# Add scripts directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from unified_trade_manager import UnifiedTradeManager

DB_PATH = Path(os.getenv('TRADE_DB_PATH', 'data/trading.db'))
STATE_PATH = Path(os.getenv('TRADE_STATE_FILE', 'data/paper_trading_state.json'))
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')

class EndOfDayCloser:
    def __init__(self):
        self.db_path = DB_PATH
        self.state_path = STATE_PATH
        # Initialize unified trade manager
        self.trade_manager = UnifiedTradeManager(
            db_path=str(DB_PATH),
            state_path=str(STATE_PATH)
        )
        
    async def _fetch_groww_price(self, symbol: str) -> float | None:
        """Try Groww live price first."""
        api_key = os.getenv('GROWW_API_KEY')
        access_token = os.getenv('GROWW_ACCESS_TOKEN')
        if not api_key or not access_token:
            return None

        symbol_mapping = {
            'NIFTY': 'NSE_INDEX|Nifty 50',
            'BANKNIFTY': 'NSE_INDEX|Nifty Bank',
            'FINNIFTY': 'NSE_INDEX|Nifty Financial Services',
        }

        instrument = symbol_mapping.get(symbol, symbol)
        url = "https://api.groww.in/v1/api/stocks_data/v1/tr_live_prices/exchange/NSE/segment/CASH/latest"
        headers = {
            'Authorization': f'Bearer {access_token}',
            'X-API-Key': api_key,
            'Content-Type': 'application/json',
        }

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(url, headers=headers, params={'symbol': instrument})
                if resp.status_code != 200:
                    return None
                data = resp.json()
                last_price = data.get('close') or data.get('ltp') or data.get('last_price')
                return float(last_price) if last_price else None
        except Exception:
            return None

    async def _fetch_yfinance_price(self, symbol: str) -> float | None:
        """Fallback to Yahoo Finance 1m close."""
        if yf is None:
            return None

        yf_mapping = {
            'NIFTY': '^NSEI',
            'BANKNIFTY': '^NSEBANK',
            'FINNIFTY': 'NIFTY_FIN_SERVICE.NS',
        }

        try:
            ticker = yf.Ticker(yf_mapping.get(symbol, symbol))
            hist = ticker.history(period='1d', interval='1m')
            if hist.empty:
                return None
            return float(hist['Close'].iloc[-1])
        except Exception:
            return None

    async def get_market_price(self, symbol: str, entry_price: float) -> tuple[float, str]:
        """
        Get current market price with sane fallback.
        Returns (price, source).
        """
        groww_price = await self._fetch_groww_price(symbol)
        if groww_price and groww_price > 0:
            return groww_price, 'groww'

        yf_price = await self._fetch_yfinance_price(symbol)
        if yf_price and yf_price > 0:
            return yf_price, 'yfinance'

        # If live feeds fail, use entry to avoid fabricated extreme P&L
        return float(entry_price), 'entry_fallback'
    
    async def close_all_positions(self) -> dict:
        """Close all open positions at market price using unified manager"""
        # Get open positions from unified manager (source of truth)
        positions = self.trade_manager.get_open_trades()
        
        if not positions:
            return {'closed': 0, 'pnl': 0, 'message': 'No open positions'}
        
        now = datetime.now()
        total_pnl = 0
        closed_count = 0
        
        for trade in positions:
            # Get realistic exit price from live feed with safe fallback
            exit_price, source = await self.get_market_price(trade.symbol, trade.entry_price)

            # Sanity guard: index moves >15% intraday are almost certainly bad ticks
            move_pct = abs((exit_price - trade.entry_price) / trade.entry_price) if trade.entry_price else 0.0
            if move_pct > 0.15:
                print(
                    f"   ⚠️  {trade.symbol} price sanity guard triggered "
                    f"({move_pct:.2%} move). Using entry price fallback."
                )
                exit_price = float(trade.entry_price)
                source = 'sanity_fallback'

            pnl = (exit_price - trade.entry_price) * trade.quantity
            total_pnl += pnl
            closed_count += 1

            # Close trade using unified manager (syncs to both DB and JSON)
            success = self.trade_manager.close_trade(
                trade_id=trade.id,
                exit_price=exit_price,
                exit_time=now,
                pnl=pnl
            )

            if success:
                print(
                    f"   ✅ Closed {trade.symbol}: exit ₹{exit_price:,.2f} "
                    f"({source}), P&L ₹{pnl:,.2f}"
                )
            else:
                print(f"   ⚠️  Failed to close {trade.symbol}")
        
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
    
    async def send_notification(self, message: str) -> bool:
        """Send Telegram notification."""
        if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
            print("⚠️  Telegram not configured")
            return False

        async with httpx.AsyncClient(timeout=8.0) as client:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
            payload = {
                'chat_id': TELEGRAM_CHAT_ID,
                'text': message,
                'parse_mode': 'Markdown'
            }
            try:
                resp = await client.post(url, json=payload)
                return resp.status_code == 200
            except Exception as e:
                print(f"❌ Failed to send Telegram: {e}")
                return False
    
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
            sent = await self.send_notification(message)
            if sent:
                print("📱 Telegram notification sent")
        
        print()
        print("✅ End of day process complete")

def main():
    closer = EndOfDayCloser()
    asyncio.run(closer.run())

if __name__ == "__main__":
    main()
