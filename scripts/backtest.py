#!/usr/bin/env python3
"""
Backtest Engine for Financial Agents
Simple backtesting framework for NIFTY/BANKNIFTY options strategies
"""

import json
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from dataclasses import dataclass, asdict
from typing import List, Optional, Dict, Callable
from pathlib import Path
import argparse

@dataclass
class Trade:
    entry_time: datetime
    exit_time: Optional[datetime]
    symbol: str
    strategy: str
    entry_price: float
    exit_price: Optional[float]
    quantity: int
    pnl: Optional[float]
    status: str  # 'open', 'closed', 'stoploss', 'target'
    
@dataclass
class BacktestResult:
    strategy: str
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    total_pnl: float
    avg_pnl_per_trade: float
    max_drawdown: float
    sharpe_ratio: float
    trades: List[Dict]

class BacktestEngine:
    def __init__(self, initial_capital: float = 100000):
        self.initial_capital = initial_capital
        self.capital = initial_capital
        self.trades: List[Trade] = []
        self.equity_curve: List[float] = [initial_capital]
        
    def load_data(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        """Load historical data - placeholder for actual data source"""
        # In production, this would load from database or API
        # For now, create sample data structure
        dates = pd.date_range(start=start_date, end=end_date, freq='D')
        data = {
            'date': dates,
            'open': np.random.normal(22000, 500, len(dates)),
            'high': np.random.normal(22200, 500, len(dates)),
            'low': np.random.normal(21800, 500, len(dates)),
            'close': np.random.normal(22100, 500, len(dates)),
            'volume': np.random.randint(1000000, 5000000, len(dates))
        }
        df = pd.DataFrame(data)
        df.set_index('date', inplace=True)
        return df
    
    def add_trade(self, trade: Trade):
        """Add a completed trade"""
        self.trades.append(trade)
        if trade.pnl is not None:
            self.capital += trade.pnl
            self.equity_curve.append(self.capital)
    
    def run_strategy(self, 
                     data: pd.DataFrame, 
                     strategy_fn: Callable,
                     symbol: str) -> BacktestResult:
        """Run a strategy over historical data"""
        
        # Run strategy function
        signals = strategy_fn(data)
        
        # Simulate trades based on signals
        for idx, (_, signal) in enumerate(signals.iterrows()):
            if signal['action'] == 'buy':
                # Get the actual timestamp from data
                data_idx = data.index[min(idx, len(data)-1)]
                trade = Trade(
                    entry_time=data_idx,
                    exit_time=data_idx + timedelta(days=int(signal.get('holding_period', 1))),
                    symbol=symbol,
                    strategy=strategy_fn.__name__,
                    entry_price=signal['price'],
                    exit_price=signal['price'] * (1 + signal.get('return_pct', 0.01)),
                    quantity=int(signal.get('quantity', 1)),
                    pnl=float(signal.get('pnl', 0)),
                    status='closed'
                )
                self.add_trade(trade)
        
        return self.calculate_metrics(strategy_fn.__name__)
    
    def calculate_metrics(self, strategy_name: str) -> BacktestResult:
        """Calculate backtest metrics"""
        if not self.trades:
            return BacktestResult(
                strategy=strategy_name,
                total_trades=0,
                winning_trades=0,
                losing_trades=0,
                win_rate=0,
                total_pnl=0,
                avg_pnl_per_trade=0,
                max_drawdown=0,
                sharpe_ratio=0,
                trades=[]
            )
        
        closed_trades = [t for t in self.trades if t.pnl is not None]
        pnls = [t.pnl for t in closed_trades]
        
        winning = [p for p in pnls if p > 0]
        losing = [p for p in pnls if p < 0]
        
        # Calculate max drawdown
        peak = self.initial_capital
        max_dd = 0
        for equity in self.equity_curve:
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak
            max_dd = max(max_dd, dd)
        
        # Calculate Sharpe ratio (simplified)
        returns = np.diff(self.equity_curve) / self.equity_curve[:-1]
        sharpe = np.mean(returns) / np.std(returns) * np.sqrt(252) if len(returns) > 1 else 0
        
        return BacktestResult(
            strategy=strategy_name,
            total_trades=len(closed_trades),
            winning_trades=len(winning),
            losing_trades=len(losing),
            win_rate=len(winning) / len(closed_trades) * 100 if closed_trades else 0,
            total_pnl=sum(pnls),
            avg_pnl_per_trade=np.mean(pnls) if pnls else 0,
            max_drawdown=max_dd * 100,
            sharpe_ratio=sharpe,
            trades=[asdict(t) for t in closed_trades[:10]]  # First 10 trades
        )
    
    def print_report(self, result: BacktestResult):
        """Print formatted report"""
        print("\n" + "="*60)
        print(f"📊 BACKTEST REPORT: {result.strategy}")
        print("="*60)
        print(f"\n📈 Performance Metrics:")
        print(f"   Total Trades:      {result.total_trades}")
        print(f"   Winning Trades:    {result.winning_trades}")
        print(f"   Losing Trades:     {result.losing_trades}")
        print(f"   Win Rate:          {result.win_rate:.1f}%")
        print(f"\n💰 Profit/Loss:")
        print(f"   Total P&L:         ₹{result.total_pnl:,.2f}")
        print(f"   Avg P&L/Trade:     ₹{result.avg_pnl_per_trade:,.2f}")
        print(f"   Return on Capital: {(result.total_pnl/self.initial_capital)*100:.2f}%")
        print(f"\n⚠️  Risk Metrics:")
        print(f"   Max Drawdown:      {result.max_drawdown:.2f}%")
        print(f"   Sharpe Ratio:      {result.sharpe_ratio:.2f}")
        print("\n" + "="*60)

# Sample Strategies
def sample_straddle_strategy(data: pd.DataFrame) -> pd.DataFrame:
    """Sample straddle strategy - buys straddle when IV is low"""
    signals = []
    for i in range(len(data)):
        # Simple logic: buy on random days for demo
        if i % 5 == 0:  # Every 5th day
            signals.append({
                'action': 'buy',
                'price': data.iloc[i]['close'],
                'quantity': 50,
                'holding_period': 1,
                'return_pct': np.random.normal(0.01, 0.02),  # Random return
                'pnl': np.random.normal(500, 1000)  # Random P&L
            })
    return pd.DataFrame(signals)

def sample_trend_following(data: pd.DataFrame) -> pd.DataFrame:
    """Sample trend following strategy"""
    signals = []
    data['sma20'] = data['close'].rolling(20).mean()
    data['sma50'] = data['close'].rolling(50).mean()
    
    for i in range(50, len(data)):
        if data.iloc[i]['sma20'] > data.iloc[i]['sma50']:
            signals.append({
                'action': 'buy',
                'price': data.iloc[i]['close'],
                'quantity': 100,
                'holding_period': 3,
                'return_pct': np.random.normal(0.015, 0.025),
                'pnl': np.random.normal(1000, 1500)
            })
    return pd.DataFrame(signals)

def main():
    parser = argparse.ArgumentParser(description='Backtest trading strategies')
    parser.add_argument('--strategy', choices=['straddle', 'trend'], default='straddle',
                       help='Strategy to backtest')
    parser.add_argument('--symbol', default='NIFTY', help='Symbol to trade')
    parser.add_argument('--start', default='2024-01-01', help='Start date')
    parser.add_argument('--end', default='2024-12-31', help='End date')
    parser.add_argument('--capital', type=float, default=100000, help='Initial capital')
    parser.add_argument('--output', help='Output JSON file')
    
    args = parser.parse_args()
    
    print(f"🚀 Starting Backtest")
    print(f"   Strategy: {args.strategy}")
    print(f"   Symbol: {args.symbol}")
    print(f"   Period: {args.start} to {args.end}")
    print(f"   Capital: ₹{args.capital:,.2f}")
    
    # Initialize engine
    engine = BacktestEngine(initial_capital=args.capital)
    
    # Load data
    data = engine.load_data(args.symbol, args.start, args.end)
    
    # Select strategy
    strategy_map = {
        'straddle': sample_straddle_strategy,
        'trend': sample_trend_following
    }
    strategy_fn = strategy_map[args.strategy]
    
    # Run backtest
    result = engine.run_strategy(data, strategy_fn, args.symbol)
    
    # Print report
    engine.print_report(result)
    
    # Save to file if requested
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w') as f:
            json.dump(asdict(result), f, indent=2, default=str)
        print(f"\n💾 Results saved to: {args.output}")
    
    return result

if __name__ == "__main__":
    main()
