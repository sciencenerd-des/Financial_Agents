#!/usr/bin/env python3
"""
Unified Trade Data Manager
Synchronizes trades between SQLite database and JSON state file
Ensures both stores are always consistent

SECURITY FIXES APPLIED:
- All SQL queries use parameterized statements (?, not f-strings/.format)
- SQLite connection timeouts enforced (10s connect, 5s busy)
- Input validation on all API parameters
- LIMIT 100 default on all queries with pagination support
"""

import json
import sqlite3
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, asdict
import logging

logger = logging.getLogger(__name__)


# ============== INPUT VALIDATION FUNCTIONS ==============

def validate_symbol(symbol: str) -> str:
    """Validate trading symbol format (3-10 uppercase chars)"""
    if not symbol or not isinstance(symbol, str):
        raise ValueError("Symbol must be a non-empty string")
    if not re.match(r'^[A-Z]{3,10}$', symbol.upper()):
        raise ValueError(f"Invalid symbol: {symbol}. Must be 3-10 uppercase letters.")
    return symbol.upper()


def validate_limit(limit: Any, max_limit: int = 100) -> int:
    """Validate query limit parameter"""
    if not isinstance(limit, int):
        try:
            limit = int(limit)
        except (ValueError, TypeError):
            raise ValueError(f"Limit must be an integer")
    if limit < 1 or limit > max_limit:
        raise ValueError(f"Limit must be between 1 and {max_limit}")
    return limit


def validate_offset(offset: Any) -> int:
    """Validate pagination offset"""
    if not isinstance(offset, int):
        try:
            offset = int(offset)
        except (ValueError, TypeError):
            raise ValueError(f"Offset must be an integer")
    if offset < 0:
        raise ValueError("Offset must be non-negative")
    return offset


# ============== DATABASE CONNECTION HELPER ==============

def get_db_connection(db_path: Path) -> sqlite3.Connection:
    """Create SQLite connection with security settings"""
    conn = sqlite3.connect(
        str(db_path),
        timeout=10.0,  # 10s connection timeout
        check_same_thread=False
    )
    conn.execute('PRAGMA busy_timeout = 5000')  # 5s busy timeout
    conn.execute('PRAGMA journal_mode = WAL')   # Better concurrency
    return conn

@dataclass
class Trade:
    id: str
    symbol: str
    strategy: str
    entry_price: float
    quantity: int
    status: str  # 'OPEN' or 'CLOSED'
    entry_time: datetime
    exit_price: Optional[float] = None
    exit_time: Optional[datetime] = None
    pnl: Optional[float] = None
    confidence: Optional[float] = None
    max_loss: Optional[float] = None
    expected_return: Optional[float] = None
    margin: Optional[float] = None


class UnifiedTradeManager:
    """
    Manages trade data across both SQLite and JSON stores.
    Automatically keeps both synchronized.
    """
    
    def __init__(self, 
                 db_path: str = 'data/trading.db',
                 state_path: str = 'data/paper_trading_state.json',
                 capital: float = 100000):
        self.db_path = Path(db_path)
        self.state_path = Path(state_path)
        self.capital = capital
        self._ensure_db_exists()
    
    def _ensure_db_exists(self):
        """Ensure database and tables exist with timeout protection."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        with get_db_connection(self.db_path) as conn:
            cursor = conn.cursor()

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS trades (
                    id TEXT PRIMARY KEY,
                    order_id TEXT,
                    symbol TEXT,
                    strategy TEXT,
                    entry_price REAL,
                    exit_price REAL,
                    quantity INTEGER,
                    entry_time TEXT,
                    exit_time TEXT,
                    pnl REAL,
                    status TEXT,
                    confidence REAL,
                    max_loss REAL,
                    expected_return REAL,
                    margin REAL
                )
            ''')

            # Data hygiene for legacy rows created by older test scripts:
            # 1) Remove orphan OPEN rows with null id that duplicate an existing trade via order_id
            cursor.execute('''
                DELETE FROM trades
                WHERE id IS NULL
                  AND order_id IS NOT NULL
                  AND EXISTS (
                      SELECT 1 FROM trades t2
                      WHERE t2.id = trades.order_id
                  )
            ''')

            # 2) Backfill missing id from order_id when safe
            cursor.execute('''
                UPDATE trades
                SET id = order_id
                WHERE id IS NULL
                  AND order_id IS NOT NULL
                  AND NOT EXISTS (
                      SELECT 1 FROM trades t2
                      WHERE t2.id = trades.order_id
                  )
            ''')

            conn.commit()
    
    # ==================== ADD TRADE ====================
    
    def add_trade(self, trade: Trade) -> bool:
        """Add a new trade to both stores"""
        try:
            # Add to SQLite
            self._add_to_db(trade)
            
            # Add to JSON state
            self._add_to_json(trade)
            
            logger.info(f"Trade {trade.id} added to both stores")
            return True
        except Exception as e:
            logger.error(f"Failed to add trade {trade.id}: {e}")
            return False
    
    def _add_to_db(self, trade: Trade):
        """Add trade to SQLite database with validation"""
        # Validate inputs
        symbol = validate_symbol(trade.symbol)
        if not trade.id:
            raise ValueError("Trade id is required")

        with get_db_connection(self.db_path) as conn:
            cursor = conn.cursor()

            cursor.execute('''
                INSERT INTO trades 
                (id, order_id, symbol, strategy, entry_price, quantity, entry_time, 
                 status, confidence, max_loss, expected_return, margin)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                trade.id,
                trade.id,  # order_id same as id for now
                symbol,
                trade.strategy,
                trade.entry_price,
                trade.quantity,
                trade.entry_time.isoformat() if trade.entry_time else None,
                trade.status,
                trade.confidence,
                trade.max_loss,
                trade.expected_return,
                trade.margin
            ))

            conn.commit()
    
    def _add_to_json(self, trade: Trade):
        """Add trade to JSON state file"""
        state = self._load_json_state()
        
        trade_dict = {
            'order_id': trade.id,
            'symbol': trade.symbol,
            'strategy': trade.strategy,
            'entry_price': trade.entry_price,
            'quantity': trade.quantity,
            'status': trade.status,
            'timestamp': trade.entry_time.isoformat(),
            'pnl': trade.pnl,
            'confidence': trade.confidence,
            'max_loss': trade.max_loss,
            'expected_return': trade.expected_return,
            'margin': trade.margin
        }
        
        state['trades'].append(trade_dict)
        state['saved_at'] = datetime.now().isoformat()
        
        self._save_json_state(state)
    
    # ==================== CLOSE TRADE ====================
    
    def close_trade(self, trade_id: str, exit_price: float, 
                    exit_time: datetime = None, pnl: float = None) -> bool:
        """Close a trade in both stores"""
        if exit_time is None:
            exit_time = datetime.now()
        
        try:
            # Close in SQLite
            self._close_in_db(trade_id, exit_price, exit_time, pnl)
            
            # Close in JSON
            self._close_in_json(trade_id, exit_price, exit_time, pnl)
            
            logger.info(f"Trade {trade_id} closed in both stores")
            return True
        except Exception as e:
            logger.error(f"Failed to close trade {trade_id}: {e}")
            return False
    
    def _close_in_db(self, trade_id: str, exit_price: float, 
                     exit_time: datetime, pnl: float):
        """Close trade in SQLite with timeout protection"""
        with get_db_connection(self.db_path) as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                UPDATE trades 
                SET status = 'CLOSED', 
                    exit_price = ?, 
                    exit_time = ?, 
                    pnl = ?
                WHERE (id = ? OR order_id = ?) AND status = 'OPEN'
            ''', (exit_price, exit_time.isoformat() if exit_time else None, pnl, trade_id, trade_id))
            
            conn.commit()
    
    def _close_in_json(self, trade_id: str, exit_price: float,
                       exit_time: datetime, pnl: float):
        """Close trade in JSON"""
        state = self._load_json_state()
        
        for trade in state['trades']:
            if trade.get('order_id') == trade_id and trade.get('status') == 'OPEN':
                trade['status'] = 'CLOSED'
                trade['exit_price'] = exit_price
                trade['exit_time'] = exit_time.isoformat()
                trade['pnl'] = pnl
                break
        
        state['saved_at'] = datetime.now().isoformat()
        self._save_json_state(state)
    
    # ==================== GET TRADES ====================
    
    def get_open_trades(self, limit: int = 100) -> List[Trade]:
        """Get all open trades (from DB, source of truth) with limit"""
        limit = validate_limit(limit)
        
        with get_db_connection(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute(
                "SELECT * FROM trades WHERE status = 'OPEN' LIMIT ?",
                (limit,)
            )
            rows = cursor.fetchall()
            
            return [self._row_to_trade(row) for row in rows]
    
    def get_closed_trades(self, limit: int = 100) -> List[Trade]:
        """Get closed trades with limit"""
        limit = validate_limit(limit)
        
        with get_db_connection(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute(
                "SELECT * FROM trades WHERE status = 'CLOSED' ORDER BY exit_time DESC LIMIT ?",
                (limit,)
            )
            rows = cursor.fetchall()
            
            return [self._row_to_trade(row) for row in rows]
    
    def get_all_trades(self, limit: int = 100, offset: int = 0) -> List[Trade]:
        """Get all trades with pagination support"""
        limit = validate_limit(limit)
        offset = validate_offset(offset)
        
        with get_db_connection(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute(
                "SELECT * FROM trades ORDER BY entry_time DESC LIMIT ? OFFSET ?",
                (limit, offset)
            )
            rows = cursor.fetchall()
            
            return [self._row_to_trade(row) for row in rows]
    
    def _row_to_trade(self, row: sqlite3.Row) -> Trade:
        """Convert DB row to Trade object"""
        return Trade(
            id=row['id'],
            symbol=row['symbol'],
            strategy=row['strategy'],
            entry_price=row['entry_price'],
            quantity=row['quantity'],
            status=row['status'],
            entry_time=datetime.fromisoformat(row['entry_time']) if row['entry_time'] else None,
            exit_price=row['exit_price'],
            exit_time=datetime.fromisoformat(row['exit_time']) if row['exit_time'] else None,
            pnl=row['pnl'],
            confidence=row['confidence'],
            max_loss=row['max_loss'],
            expected_return=row['expected_return'],
            margin=row['margin']
        )
    
    # ==================== SYNC OPERATIONS ====================
    
    def sync_json_to_db(self) -> bool:
        """
        Sync JSON state to database (use when JSON is source of truth)
        """
        try:
            state = self._load_json_state()
            json_trades = state.get('trades', [])
            
            with get_db_connection(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Clear existing open trades from DB
                cursor.execute("DELETE FROM trades WHERE status = 'OPEN'")
                
                # Re-insert from JSON
                for t in json_trades:
                    if t.get('status') == 'OPEN':
                        # Validate symbol before insert
                        try:
                            symbol = validate_symbol(t.get('symbol', ''))
                        except ValueError:
                            logger.warning(f"Skipping trade with invalid symbol: {t}")
                            continue
                        
                        cursor.execute('''
                            INSERT OR REPLACE INTO trades 
                            (id, order_id, symbol, strategy, entry_price, quantity, 
                             entry_time, status, confidence, max_loss, expected_return, margin)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ''', (
                            t.get('order_id'),
                            t.get('order_id'),
                            symbol,
                            t.get('strategy'),
                            t.get('entry_price'),
                            t.get('quantity'),
                            t.get('timestamp'),
                            t.get('status'),
                            t.get('confidence'),
                            t.get('max_loss'),
                            t.get('expected_return'),
                            t.get('margin')
                        ))
                
                conn.commit()
            
            logger.info(f"Synced {len(json_trades)} trades from JSON to DB")
            return True
        except Exception as e:
            logger.error(f"Failed to sync JSON to DB: {e}")
            return False
    
    def sync_db_to_json(self) -> bool:
        """
        Sync database to JSON state (use when DB is source of truth)
        """
        try:
            trades = self.get_all_trades()
            
            state = {
                'capital': self.capital,
                'trades': [
                    {
                        'order_id': t.id,
                        'symbol': t.symbol,
                        'strategy': t.strategy,
                        'entry_price': t.entry_price,
                        'quantity': t.quantity,
                        'status': t.status,
                        'timestamp': t.entry_time.isoformat() if t.entry_time else None,
                        'exit_price': t.exit_price,
                        'exit_time': t.exit_time.isoformat() if t.exit_time else None,
                        'pnl': t.pnl,
                        'confidence': t.confidence,
                        'max_loss': t.max_loss,
                        'expected_return': t.expected_return,
                        'margin': t.margin
                    }
                    for t in trades
                ],
                'saved_at': datetime.now().isoformat()
            }
            
            self._save_json_state(state)
            logger.info(f"Synced {len(trades)} trades from DB to JSON")
            return True
        except Exception as e:
            logger.error(f"Failed to sync DB to JSON: {e}")
            return False
    
    def full_sync(self, source_of_truth: str = 'db') -> bool:
        """
        Full synchronization between stores
        source_of_truth: 'db' or 'json' - which store to treat as canonical
        """
        if source_of_truth == 'db':
            return self.sync_db_to_json()
        else:
            return self.sync_json_to_db()
    
    def clear_all(self) -> bool:
        """Clear all trades from both stores"""
        try:
            # Clear DB with timeout
            with get_db_connection(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM trades")
                conn.commit()
            
            # Clear JSON
            state = {
                'capital': self.capital,
                'trades': [],
                'saved_at': datetime.now().isoformat()
            }
            self._save_json_state(state)
            
            logger.info("Cleared all trades from both stores")
            return True
        except Exception as e:
            logger.error(f"Failed to clear all trades: {e}")
            return False
    
    # ==================== JSON HELPERS ====================
    
    def _load_json_state(self) -> Dict:
        """Load JSON state file"""
        if not self.state_path.exists():
            return {'capital': self.capital, 'trades': [], 'saved_at': None}
        
        with open(self.state_path, 'r') as f:
            return json.load(f)
    
    def _save_json_state(self, state: Dict):
        """Save JSON state file"""
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.state_path, 'w') as f:
            json.dump(state, f, indent=2)
    
    # ==================== STATS ====================
    
    def get_stats(self) -> Dict[str, Any]:
        """Get trading statistics"""
        trades = self.get_all_trades()
        open_trades = [t for t in trades if t.status == 'OPEN']
        closed_trades = [t for t in trades if t.status == 'CLOSED']
        
        realized_pnl = sum(t.pnl for t in closed_trades if t.pnl)
        winning_trades = sum(1 for t in closed_trades if t.pnl and t.pnl > 0)
        losing_trades = len(closed_trades) - winning_trades
        
        return {
            'total_trades': len(trades),
            'open_positions': len(open_trades),
            'closed_trades': len(closed_trades),
            'realized_pnl': realized_pnl,
            'winning_trades': winning_trades,
            'losing_trades': losing_trades,
            'win_rate': (winning_trades / len(closed_trades) * 100) if closed_trades else 0
        }
    
    # ==================== LIVE P&L WRAPPERS (from data_store) ====================
    
    async def get_live_pnl(self, trade_id: str) -> float:
        """
        Calculate live P&L for a specific trade using current market price from Groww.
        
        Args:
            trade_id: ID of the trade to calculate P&L for
            
        Returns:
            Current unrealized P&L for the trade (0.0 if trade not found or error)
        """
        try:
            # Import data_store here to avoid circular imports
            import sys
            from pathlib import Path
            mission_control_path = Path(__file__).parent.parent / 'Mission_Control'
            if str(mission_control_path) not in sys.path:
                sys.path.insert(0, str(mission_control_path))
            
            from data_store import DataStore
            
            with DataStore() as store:
                return await store.get_live_pnl(trade_id)
        except Exception as e:
            logger.error(f"Failed to get live P&L for trade {trade_id}: {e}")
            return 0.0
    
    async def get_all_live_pnl(self) -> Dict[str, float]:
        """
        Calculate live P&L for all open trades using current market prices.
        
        Returns:
            Dictionary mapping trade_id to unrealized P&L
        """
        try:
            # Import data_store here to avoid circular imports
            import sys
            from pathlib import Path
            mission_control_path = Path(__file__).parent.parent / 'Mission_Control'
            if str(mission_control_path) not in sys.path:
                sys.path.insert(0, str(mission_control_path))
            
            from data_store import DataStore
            
            with DataStore() as store:
                return await store.get_all_live_pnl()
        except Exception as e:
            logger.error(f"Failed to get all live P&L: {e}")
            return {}


    # ==================== LIVE P&L (yfinance fallback) ====================
    
    def get_live_pnl(self, trade_id: str) -> float:
        """
        Calculate unrealized P&L using current market price.
        Uses yfinance as fallback since Groww API requires async.
        
        Args:
            trade_id: ID of the trade
            
        Returns:
            Unrealized P&L (0.0 if trade not found or error)
        """
        try:
            # Find the trade
            trade = None
            for t in self.get_open_trades():
                if t.id == trade_id:
                    trade = t
                    break
            
            if not trade:
                logger.warning(f"Trade {trade_id} not found or not open")
                return 0.0
            
            # Try to get current price using yfinance
            try:
                import yfinance as yf
                
                # Map symbol to yfinance format
                symbol_map = {
                    'NIFTY': '^NSEI',
                    'BANKNIFTY': '^NSEBANK',
                    'FINNIFTY': 'NIFTY_FIN_SERVICE.NS'
                }
                yf_symbol = symbol_map.get(trade.symbol.upper(), trade.symbol)
                
                ticker = yf.Ticker(yf_symbol)
                data = ticker.history(period='1d', interval='1m')
                
                if not data.empty:
                    current_price = float(data['Close'].iloc[-1])
                else:
                    logger.warning(f"No price data for {trade.symbol}")
                    return 0.0
                
                # Calculate P&L (assuming BUY for now, can extend for SELL)
                pnl = (current_price - trade.entry_price) * trade.quantity
                return pnl
                
            except ImportError:
                logger.warning("yfinance not installed, cannot calculate live P&L")
                return 0.0
            except Exception as e:
                logger.warning(f"Error fetching price for {trade.symbol}: {e}")
                return 0.0
                
        except Exception as e:
            logger.error(f"Error calculating live P&L for {trade_id}: {e}")
            return 0.0
    
    def get_all_live_pnl(self) -> Dict[str, float]:
        """
        Calculate unrealized P&L for all open trades.
        
        Returns:
            Dict mapping trade_id to unrealized P&L
        """
        result = {}
        open_trades = self.get_open_trades()
        
        for trade in open_trades:
            result[trade.id] = self.get_live_pnl(trade.id)
        
        return result
    
    def get_portfolio_live_pnl(self) -> Dict[str, Any]:
        """
        Get complete portfolio P&L summary including live unrealized P&L.
        
        Returns:
            Dict with total_realized, total_unrealized, total_pnl, etc.
        """
        stats = self.get_stats()
        unrealized = self.get_all_live_pnl()
        
        total_unrealized = sum(unrealized.values())
        
        return {
            'total_realized': stats['realized_pnl'],
            'total_unrealized': total_unrealized,
            'total_pnl': stats['realized_pnl'] + total_unrealized,
            'open_positions_count': len(unrealized),
            'open_positions_pnl': unrealized,
            'win_rate': stats['win_rate'],
            'winning_trades': stats['winning_trades'],
            'losing_trades': stats['losing_trades']
        }


# ==================== CLI INTERFACE ====================

if __name__ == '__main__':
    import argparse
    
    parser = argparse.ArgumentParser(description='Unified Trade Data Manager')
    parser.add_argument('--sync', choices=['db-to-json', 'json-to-db', 'auto'],
                       help='Synchronize data stores')
    parser.add_argument('--clear', action='store_true',
                       help='Clear all trades')
    parser.add_argument('--stats', action='store_true',
                       help='Show trading statistics')
    parser.add_argument('--db-path', default='data/trading.db',
                       help='Path to SQLite database')
    parser.add_argument('--state-path', default='data/paper_trading_state.json',
                       help='Path to JSON state file')
    
    args = parser.parse_args()
    
    manager = UnifiedTradeManager(
        db_path=args.db_path,
        state_path=args.state_path
    )
    
    if args.clear:
        if manager.clear_all():
            print("✅ All trades cleared from both stores")
        else:
            print("❌ Failed to clear trades")
    
    elif args.sync == 'db-to-json':
        if manager.sync_db_to_json():
            print("✅ Synced DB → JSON")
        else:
            print("❌ Sync failed")
    
    elif args.sync == 'json-to-db':
        if manager.sync_json_to_db():
            print("✅ Synced JSON → DB")
        else:
            print("❌ Sync failed")
    
    elif args.sync == 'auto':
        # Auto-detect which store has more recent data
        db_count = len(manager.get_all_trades())
        json_count = len(manager._load_json_state().get('trades', []))
        
        if db_count >= json_count:
            print(f"DB has {db_count} trades, JSON has {json_count}. Syncing DB → JSON")
            manager.sync_db_to_json()
        else:
            print(f"JSON has {json_count} trades, DB has {db_count}. Syncing JSON → DB")
            manager.sync_json_to_db()
    
    elif args.stats:
        stats = manager.get_stats()
        print("\n📊 Trading Statistics")
        print("=" * 40)
        print(f"Total Trades: {stats['total_trades']}")
        print(f"Open Positions: {stats['open_positions']}")
        print(f"Closed Trades: {stats['closed_trades']}")
        print(f"Realized P&L: ₹{stats['realized_pnl']:,.2f}")
        print(f"Win Rate: {stats['win_rate']:.1f}%")
        print(f"Winning: {stats['winning_trades']} | Losing: {stats['losing_trades']}")
    
    else:
        # Default: show current state
        stats = manager.get_stats()
        print(f"\n📁 DB: {args.db_path}")
        print(f"📄 JSON: {args.state_path}")
        print(f"\n📊 Trades: {stats['total_trades']} total, {stats['open_positions']} open")
        print(f"💰 Realized P&L: ₹{stats['realized_pnl']:,.2f}")
        print("\nUse --help for available commands")
