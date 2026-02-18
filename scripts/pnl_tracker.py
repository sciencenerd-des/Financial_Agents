#!/usr/bin/env python3
"""
P&L Tracker - SQLite database for tracking trading performance
"""

import sqlite3
import json
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional
from dataclasses import dataclass

@dataclass
class TradeRecord:
    id: int
    order_id: str
    symbol: str
    strategy: str
    entry_price: float
    exit_price: Optional[float]
    quantity: int
    entry_time: datetime
    exit_time: Optional[datetime]
    pnl: Optional[float]
    status: str  # 'OPEN', 'CLOSED', 'CANCELLED'
    tags: str  # JSON string

class PnLTracker:
    def __init__(self, db_path: str = "data/trading.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()
    
    def init_db(self):
        """Initialize database tables"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id TEXT UNIQUE NOT NULL,
                    symbol TEXT NOT NULL,
                    strategy TEXT NOT NULL,
                    entry_price REAL NOT NULL,
                    exit_price REAL,
                    quantity INTEGER NOT NULL,
                    entry_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    exit_time TIMESTAMP,
                    pnl REAL,
                    status TEXT DEFAULT 'OPEN',
                    tags TEXT DEFAULT '{}'
                )
            """)
            
            conn.execute("""
                CREATE TABLE IF NOT EXISTS daily_summary (
                    date DATE PRIMARY KEY,
                    total_trades INTEGER DEFAULT 0,
                    winning_trades INTEGER DEFAULT 0,
                    losing_trades INTEGER DEFAULT 0,
                    total_pnl REAL DEFAULT 0,
                    max_drawdown REAL DEFAULT 0,
                    sharpe_ratio REAL DEFAULT 0,
                    notes TEXT
                )
            """)
            
            conn.commit()
    
    def add_trade(self, order_id: str, symbol: str, strategy: str,
                  entry_price: float, quantity: int, tags: Dict = None) -> int:
        """Add a new trade"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                """INSERT INTO trades (order_id, symbol, strategy, entry_price, quantity, tags)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (order_id, symbol, strategy, entry_price, quantity, 
                 json.dumps(tags or {}))
            )
            conn.commit()
            return cursor.lastrowid
    
    def close_trade(self, order_id: str, exit_price: float, 
                    exit_time: Optional[datetime] = None) -> bool:
        """Close a trade and calculate P&L"""
        exit_time = exit_time or datetime.now()
        
        with sqlite3.connect(self.db_path) as conn:
            # Get trade details
            cursor = conn.execute(
                "SELECT entry_price, quantity FROM trades WHERE order_id = ? AND status = 'OPEN'",
                (order_id,)
            )
            row = cursor.fetchone()
            
            if not row:
                return False
            
            entry_price, quantity = row
            pnl = (exit_price - entry_price) * quantity
            
            # Update trade
            conn.execute(
                """UPDATE trades 
                   SET exit_price = ?, exit_time = ?, pnl = ?, status = 'CLOSED'
                   WHERE order_id = ?""",
                (exit_price, exit_time, pnl, order_id)
            )
            conn.commit()
            return True
    
    def get_open_positions(self) -> List[TradeRecord]:
        """Get all open positions"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(
                "SELECT * FROM trades WHERE status = 'OPEN' ORDER BY entry_time DESC"
            )
            return [TradeRecord(**dict(row)) for row in cursor.fetchall()]
    
    def get_trade_history(self, limit: int = 100) -> List[TradeRecord]:
        """Get trade history"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(
                "SELECT * FROM trades ORDER BY entry_time DESC LIMIT ?",
                (limit,)
            )
            return [TradeRecord(**dict(row)) for row in cursor.fetchall()]
    
    def get_summary(self, days: int = 30) -> Dict:
        """Get trading summary for last N days"""
        with sqlite3.connect(self.db_path) as conn:
            # Overall stats
            cursor = conn.execute("""
                SELECT 
                    COUNT(*) as total_trades,
                    SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as winning_trades,
                    SUM(CASE WHEN pnl < 0 THEN 1 ELSE 0 END) as losing_trades,
                    SUM(pnl) as total_pnl,
                    AVG(pnl) as avg_pnl
                FROM trades
                WHERE status = 'CLOSED'
                AND exit_time >= date('now', '-{} days')
            """.format(days))
            
            row = cursor.fetchone()
            total = row[0] or 0
            winning = row[1] or 0
            losing = row[2] or 0
            total_pnl = row[3] or 0
            avg_pnl = row[4] or 0
            
            # Daily breakdown
            cursor = conn.execute("""
                SELECT 
                    date(exit_time) as date,
                    COUNT(*) as trades,
                    SUM(pnl) as pnl
                FROM trades
                WHERE status = 'CLOSED'
                AND exit_time >= date('now', '-{} days')
                GROUP BY date(exit_time)
                ORDER BY date DESC
            """.format(days))
            
            daily = [{'date': r[0], 'trades': r[1], 'pnl': r[2]} for r in cursor.fetchall()]
            
            return {
                'total_trades': total or 0,
                'winning_trades': winning or 0,
                'losing_trades': losing or 0,
                'total_pnl': total_pnl or 0,
                'avg_pnl_per_trade': avg_pnl or 0,
                'win_rate': (winning / (winning + losing) * 100) if (winning + losing) > 0 else 0,
                'daily_breakdown': daily
            }
    
    def export_for_grafana(self, output_path: str = "data/grafana_metrics.json"):
        """Export metrics in format suitable for Grafana"""
        summary = self.get_summary(days=30)
        
        # Convert to time series format
        metrics = {
            'version': 1,
            'trading_summary': summary,
            'exported_at': datetime.now().isoformat()
        }
        
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w') as f:
            json.dump(metrics, f, indent=2, default=str)
        
        print(f"📊 Exported metrics to {output_path}")

def main():
    tracker = PnLTracker()
    
    # Show summary
    summary = tracker.get_summary(days=30)
    print("📊 Trading Summary (Last 30 Days)")
    print("="*40)
    print(f"Total Trades: {summary['total_trades']}")
    print(f"Winning: {summary['winning_trades']} | Losing: {summary['losing_trades']}")
    print(f"Win Rate: {summary['win_rate']:.1f}%")
    print(f"Total P&L: ₹{summary['total_pnl']:,.2f}")
    print(f"Avg P&L/Trade: ₹{summary['avg_pnl_per_trade']:,.2f}")
    print()
    
    # Show open positions
    open_pos = tracker.get_open_positions()
    if open_pos:
        print(f"🔓 Open Positions: {len(open_pos)}")
        for pos in open_pos:
            print(f"   {pos.symbol} ({pos.strategy}) - Entry: ₹{pos.entry_price}")
    else:
        print("🔓 No open positions")
    
    # Export for Grafana
    tracker.export_for_grafana()

if __name__ == "__main__":
    main()
