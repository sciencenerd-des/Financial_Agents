#!/usr/bin/env python3
"""
EMERGENCY POSITION CLOSER
Closes ALL open positions immediately - violation of intraday rule
"""

import sqlite3
import json
from datetime import datetime
from pathlib import Path

DB_PATH = Path("data/trading.db")
STATE_PATH = Path("data/paper_trading_state.json")

def emergency_close_all():
    """Close all open positions immediately"""
    print("🚨 EMERGENCY: Closing ALL open positions")
    print("=" * 60)
    
    if not DB_PATH.exists():
        print("❌ No trading database found")
        return
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Get all open positions
    cursor.execute("""
        SELECT order_id, symbol, entry_price, quantity, entry_time
        FROM trades WHERE status = 'OPEN'
    """)
    
    open_positions = cursor.fetchall()
    
    if not open_positions:
        print("✅ No open positions found")
        conn.close()
        return
    
    print(f"⚠️  Found {len(open_positions)} open positions to close:")
    
    total_pnl = 0
    now = datetime.now()
    
    for pos in open_positions:
        order_id, symbol, entry_price, qty, entry_time = pos
        
        # Simulate exit at current mock price (in production, get market price)
        exit_price = entry_price * 0.995  # Simulate small loss for forced close
        pnl = (exit_price - entry_price) * qty
        total_pnl += pnl
        
        print(f"  Closing {symbol} @ ₹{exit_price:,.2f} (PnL: ₹{pnl:,.2f})")
        
        # Update database
        cursor.execute("""
            UPDATE trades 
            SET status = 'CLOSED',
                exit_price = ?,
                exit_time = ?,
                pnl = ?
            WHERE order_id = ?
        """, (exit_price, now.isoformat(), pnl, order_id))
    
    conn.commit()
    conn.close()
    
    # Update state file
    if STATE_PATH.exists():
        with open(STATE_PATH, 'r') as f:
            state = json.load(f)
        
        state['trades'] = []
        state['saved_at'] = now.isoformat()
        
        with open(STATE_PATH, 'w') as f:
            json.dump(state, f, indent=2)
    
    print()
    print(f"📊 Total P&L from forced closes: ₹{total_pnl:,.2f}")
    print(f"✅ All {len(open_positions)} positions closed at {now.strftime('%H:%M:%S')}")
    print()
    print("⚠️  WARNING: These were held overnight - violating intraday scalping rule!")
    print("🔧 Fix required: End-of-day auto-close mechanism")

if __name__ == "__main__":
    emergency_close_all()
