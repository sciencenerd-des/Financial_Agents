#!/usr/bin/env python3
"""
Paper Trading Executor - Integrates with Groww API for paper trading
"""

import os
import json
import asyncio
from datetime import datetime
from typing import Optional, Dict, Any
from dataclasses import dataclass

from dotenv import load_dotenv
load_dotenv()

try:
    from growwapi import GrowwClient
except ImportError:
    print("⚠️  growwapi not installed. Install with: pip install growwapi")
    GrowwClient = None

try:
    import yfinance as yf
except ImportError:
    yf = None

@dataclass
class TradeExecution:
    order_id: str
    symbol: str
    strategy: str
    entry_price: float
    quantity: int
    status: str
    timestamp: datetime
    pnl: Optional[float] = None

class PaperTradingExecutor:
    def __init__(self):
        self.client = None
        self.paper_mode = True
        self.trades: list = []
        self.capital = 100000  # Paper trading capital
        self.positions: Dict[str, Any] = {}
        
    async def init(self):
        """Initialize Groww client"""
        if not GrowwClient:
            print("❌ Groww API not available")
            return False
            
        api_key = os.getenv('GROWW_API_KEY')
        access_token = os.getenv('GROWW_ACCESS_TOKEN')
        
        if not api_key:
            print("❌ GROWW_API_KEY not set")
            return False
        
        try:
            self.client = GrowwClient(api_key=api_key, access_token=access_token)
            print("✅ Groww client initialized (Paper Trading Mode)")
            return True
        except Exception as e:
            print(f"❌ Failed to initialize Groww client: {e}")
            return False
    
    async def _fetch_yfinance_price(self, symbol: str) -> float:
        """Fallback price fetcher using yfinance"""
        if not yf:
            print("⚠️  yfinance not available, using default price")
            return 22000.0
        
        try:
            # Convert symbol format if needed (e.g., NIFTY -> ^NSEI)
            yf_symbol = symbol.replace('NIFTY', '^NSEI').replace('BANKNIFTY', '^NSEBANK')
            ticker = yf.Ticker(yf_symbol)
            info = ticker.info
            return info.get('regularMarketPrice', 22000.0)
        except Exception as e:
            print(f"⚠️  yfinance fallback failed: {e}")
            return 22000.0
    
    async def fetch_market_price(self, symbol: str) -> float:
        """Get real-time price from Groww API"""
        if self.client:
            try:
                # Use Groww client to fetch quote
                quote = await self.client.get_quote(symbol)
                return quote['ltp']  # Last traded price
            except Exception as e:
                print(f"⚠️ Groww API failed: {e}")
        
        # Fallback to yfinance
        return await self._fetch_yfinance_price(symbol)
    
    async def execute_paper_trade(self, workflow: Dict) -> TradeExecution:
        """Execute a paper trade (simulated, no real money)"""
        payload = workflow.get('payload', {})
        trade_plan = payload.get('trade_plan', {})
        
        symbol = trade_plan.get('symbol', 'NIFTY')
        strategy = trade_plan.get('strategy', 'unknown')
        
        # Get REAL entry price from market
        entry_price = await self.fetch_market_price(symbol)
        quantity = 50  # 1 lot of NIFTY
        
        trade = TradeExecution(
            order_id=f"PAPER-{datetime.now().strftime('%Y%m%d%H%M%S')}",
            symbol=symbol,
            strategy=strategy,
            entry_price=entry_price,
            quantity=quantity,
            status='OPEN',
            timestamp=datetime.now()
        )
        
        self.trades.append(trade)
        self.positions[symbol] = trade
        
        print(f"📊 Paper Trade Executed:")
        print(f"   Order ID: {trade.order_id}")
        print(f"   Symbol: {symbol}")
        print(f"   Strategy: {strategy}")
        print(f"   Entry: ₹{entry_price}")
        print(f"   Qty: {quantity}")
        
        return trade
    
    async def close_position(self, symbol: str) -> Optional[TradeExecution]:
        """Close a paper trading position"""
        if symbol not in self.positions:
            print(f"❌ No open position for {symbol}")
            return None
        
        # Get REAL exit price from market
        exit_price = await self.fetch_market_price(symbol)
        
        trade = self.positions[symbol]
        trade.status = 'CLOSED'
        trade.pnl = (exit_price - trade.entry_price) * trade.quantity
        
        del self.positions[symbol]
        
        print(f"📊 Position Closed:")
        print(f"   Order ID: {trade.order_id}")
        print(f"   Exit: ₹{exit_price}")
        print(f"   P&L: ₹{trade.pnl:,.2f}")
        
        return trade
    
    def get_pnl_summary(self) -> Dict[str, Any]:
        """Get P&L summary"""
        closed_trades = [t for t in self.trades if t.status == 'CLOSED']
        open_trades = [t for t in self.trades if t.status == 'OPEN']
        
        total_pnl = sum(t.pnl for t in closed_trades if t.pnl)
        winning_trades = len([t for t in closed_trades if t.pnl and t.pnl > 0])
        losing_trades = len([t for t in closed_trades if t.pnl and t.pnl < 0])
        
        return {
            'total_trades': len(self.trades),
            'closed_trades': len(closed_trades),
            'open_positions': len(open_trades),
            'winning_trades': winning_trades,
            'losing_trades': losing_trades,
            'total_pnl': total_pnl,
            'win_rate': (winning_trades / len(closed_trades) * 100) if closed_trades else 0,
            'current_capital': self.capital + total_pnl,
            'positions': [
                {
                    'symbol': t.symbol,
                    'strategy': t.strategy,
                    'entry': t.entry_price,
                    'qty': t.quantity,
                    'order_id': t.order_id
                }
                for t in open_trades
            ]
        }
    
    def save_state(self, filepath: str = 'data/paper_trading_state.json'):
        """Save trading state to file"""
        import os
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        
        state = {
            'capital': self.capital,
            'trades': [
                {
                    'order_id': t.order_id,
                    'symbol': t.symbol,
                    'strategy': t.strategy,
                    'entry_price': t.entry_price,
                    'quantity': t.quantity,
                    'status': t.status,
                    'timestamp': t.timestamp.isoformat(),
                    'pnl': t.pnl
                }
                for t in self.trades
            ],
            'saved_at': datetime.now().isoformat()
        }
        
        with open(filepath, 'w') as f:
            json.dump(state, f, indent=2)
        
        print(f"💾 Trading state saved to {filepath}")
    
    def load_state(self, filepath: str = 'data/paper_trading_state.json'):
        """Load trading state from file"""
        import os
        if not os.path.exists(filepath):
            print(f"⚠️  No state file found at {filepath}")
            return
        
        with open(filepath, 'r') as f:
            state = json.load(f)
        
        self.capital = state.get('capital', 100000)
        
        for t in state.get('trades', []):
            trade = TradeExecution(
                order_id=t['order_id'],
                symbol=t['symbol'],
                strategy=t['strategy'],
                entry_price=t['entry_price'],
                quantity=t['quantity'],
                status=t['status'],
                timestamp=datetime.fromisoformat(t['timestamp']),
                pnl=t.get('pnl')
            )
            self.trades.append(trade)
            if trade.status == 'OPEN':
                self.positions[trade.symbol] = trade
        
        print(f"📂 Loaded {len(self.trades)} trades from {filepath}")

async def main():
    """Test the executor"""
    executor = PaperTradingExecutor()
    await executor.init()
    
    # Load previous state
    executor.load_state()
    
    # Show summary
    summary = executor.get_pnl_summary()
    print("\n📊 Paper Trading Summary:")
    print(f"   Total Trades: {summary['total_trades']}")
    print(f"   Total P&L: ₹{summary['total_pnl']:,.2f}")
    print(f"   Win Rate: {summary['win_rate']:.1f}%")
    print(f"   Current Capital: ₹{summary['current_capital']:,.2f}")
    print(f"   Open Positions: {summary['open_positions']}")
    
    # Save state
    executor.save_state()
    
    # Test price fetching
    print("\n🧪 Testing price fetching...")
    test_price = await executor.fetch_market_price('NIFTY')
    print(f"   NIFTY current price: ₹{test_price}")

if __name__ == "__main__":
    asyncio.run(main())
