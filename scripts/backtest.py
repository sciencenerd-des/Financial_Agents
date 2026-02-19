#!/usr/bin/env python3
"""
Backtest Engine for Financial Agents - Async Version with Timeouts
Simple backtesting framework for NIFTY/BANKNIFTY options strategies

Fixes:
- Async yfinance downloads with asyncio.to_thread()
- Parallel strategy execution with asyncio.gather()
- Per-strategy timeout (45s max)
- Data caching to avoid re-downloading
- Partial results on timeout
- Reduced backtest period (15 days)
"""

import asyncio
import json
import os
import pickle
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Dict, Callable, Any
from functools import lru_cache

import aiohttp
import numpy as np
import pandas as pd
import yfinance as yf
import logging

# Load environment variables from .env file
from dotenv import load_dotenv
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Constants
DATA_CACHE_DIR = Path("~/.cache/financial_agents/backtest").expanduser()
DATA_CACHE_DIR.mkdir(parents=True, exist_ok=True)
CACHE_TTL_HOURS = 6  # Cache data for 6 hours
DEFAULT_BACKTEST_DAYS = 15  # Reduced from 30 to 15 days for speed
STRATEGY_TIMEOUT_SECONDS = 45  # Per-strategy timeout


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
    execution_time_ms: float
    timed_out: bool = False
    partial: bool = False


class DataCache:
    """Simple file-based cache for yfinance data."""
    
    @staticmethod
    def _get_cache_key(symbol: str, start_date: str, end_date: str) -> str:
        return f"{symbol}_{start_date}_{end_date}"
    
    @staticmethod
    def _get_cache_path(cache_key: str) -> Path:
        return DATA_CACHE_DIR / f"{cache_key.replace('/', '_')}.pkl"
    
    @classmethod
    def get(cls, symbol: str, start_date: str, end_date: str) -> Optional[pd.DataFrame]:
        """Get cached data if it exists and is not expired."""
        cache_key = cls._get_cache_key(symbol, start_date, end_date)
        cache_path = cls._get_cache_path(cache_key)
        
        if not cache_path.exists():
            return None
        
        # Check if cache is expired
        cache_age = datetime.now() - datetime.fromtimestamp(cache_path.stat().st_mtime)
        if cache_age > timedelta(hours=CACHE_TTL_HOURS):
            cache_path.unlink()
            return None
        
        try:
            with open(cache_path, 'rb') as f:
                return pickle.load(f)
        except Exception:
            return None
    
    @classmethod
    def set(cls, symbol: str, start_date: str, end_date: str, data: pd.DataFrame) -> None:
        """Cache the data."""
        cache_key = cls._get_cache_key(symbol, start_date, end_date)
        cache_path = cls._get_cache_path(cache_key)
        
        try:
            with open(cache_path, 'wb') as f:
                pickle.dump(data, f)
        except Exception as e:
            print(f"⚠️ Cache write failed: {e}")


async def fetch_groww_historical(symbol: str, days: int) -> Optional[pd.DataFrame]:
    """Fetch historical OHLCV data from Groww API.
    
    Args:
        symbol: Trading symbol (e.g., 'NIFTY', 'RELIANCE')
        days: Number of days of historical data to fetch
        
    Returns:
        DataFrame with OHLCV data or None if fetch fails
    """
    api_key = os.getenv('GROWW_API_KEY')
    if not api_key:
        logger.warning("GROWW_API_KEY not set, skipping Groww data fetch")
        return None
    
    # Map common symbols to Groww format
    symbol_map = {
        'NIFTY': 'NSE_INDEX|Nifty 50',
        'BANKNIFTY': 'NSE_INDEX|Nifty Bank',
        'FINNIFTY': 'NSE_INDEX|Nifty Financial Services',
        'SENSEX': 'BSE_INDEX|SENSEX',
        'INDIAVIX': 'NSE_INDEX|India VIX'
    }
    
    groww_symbol = symbol_map.get(symbol.upper(), symbol)
    
    # Calculate date range
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)
    
    # Groww API endpoint for historical data
    url = "https://groww.in/v1/api/stocks_chart/v2/chart"
    
    params = {
        'symbol': groww_symbol,
        'exchange': 'NSE',
        'interval': '1d',
        'from': int(start_date.timestamp()),
        'to': int(end_date.timestamp())
    }
    
    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json',
        'User-Agent': 'Mozilla/5.0 (compatible; FinancialAgents/1.0)'
    }
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params, headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as response:
                if response.status != 200:
                    logger.warning(f"Groww API returned {response.status} for {symbol}")
                    return None
                
                data = await response.json()
                
                if not data or 'candles' not in data or not data['candles']:
                    logger.warning(f"No data returned from Groww for {symbol}")
                    return None
                
                # Parse Groww candle data [timestamp, open, high, low, close, volume]
                candles = data['candles']
                df_data = {
                    'Open': [c[1] for c in candles],
                    'High': [c[2] for c in candles],
                    'Low': [c[3] for c in candles],
                    'Close': [c[4] for c in candles],
                    'Volume': [c[5] for c in candles]
                }
                
                # Convert timestamps to datetime index
                timestamps = [datetime.fromtimestamp(c[0] / 1000) for c in candles]
                df = pd.DataFrame(df_data, index=timestamps)
                
                logger.info(f"✅ Fetched {len(df)} rows from Groww for {symbol}")
                return df
                
    except asyncio.TimeoutError:
        logger.warning(f"⏱️ Timeout fetching {symbol} from Groww")
        return None
    except Exception as e:
        logger.warning(f"⚠️ Error fetching {symbol} from Groww: {e}")
        return None


async def fetch_yfinance_data(symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
    """Fetch data from yfinance using asyncio.to_thread() to avoid blocking."""
    # Map symbols to yfinance tickers
    symbol_map = {
        'NIFTY': '^NSEI',
        'BANKNIFTY': '^NSEBANK',
        'FINNIFTY': 'NIFTYFIN.NS',
        'SENSEX': '^BSESN',
        'INDIAVIX': '^INDIAVIX'
    }
    
    yf_symbol = symbol_map.get(symbol, symbol)
    
    def _fetch():
        ticker = yf.Ticker(yf_symbol)
        # Fetch more data than needed to ensure we have enough
        df = ticker.history(start=start_date, end=end_date, interval='1d', auto_adjust=False)
        return df
    
    return await asyncio.to_thread(_fetch)


async def load_data_with_cache(symbol: str, days: int = DEFAULT_BACKTEST_DAYS) -> pd.DataFrame:
    """Load data with caching support.
    
    Tries Groww API first for real-time data, falls back to yfinance if unavailable.
    """
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)
    
    start_str = start_date.strftime('%Y-%m-%d')
    end_str = end_date.strftime('%Y-%m-%d')
    
    # Try cache first
    cached_data = DataCache.get(symbol, start_str, end_str)
    if cached_data is not None:
        print(f"📦 Using cached data for {symbol} ({len(cached_data)} rows)")
        return cached_data
    
    # Try Groww API first for real historical data
    print(f"📡 Fetching {symbol} data from Groww API...")
    try:
        groww_data = await asyncio.wait_for(
            fetch_groww_historical(symbol, days),
            timeout=30.0
        )
        
        if groww_data is not None and not groww_data.empty:
            # Cache the Groww data
            DataCache.set(symbol, start_str, end_str, groww_data)
            print(f"✅ Using Groww data: {len(groww_data)} rows for {symbol}")
            return groww_data
    except asyncio.TimeoutError:
        print(f"⏱️ Groww API timeout for {symbol}, trying yfinance...")
    except Exception as e:
        print(f"⚠️ Groww API error for {symbol}: {e}, trying yfinance...")
    
    # Fallback to yfinance
    print(f"📡 Fetching {symbol} data from yfinance...")
    try:
        data = await asyncio.wait_for(
            fetch_yfinance_data(symbol, start_str, end_str),
            timeout=30.0
        )
        
        if data.empty:
            raise ValueError(f"No data returned for {symbol}")
        
        # Cache the data
        DataCache.set(symbol, start_str, end_str, data)
        print(f"✅ Fetched {len(data)} rows from yfinance for {symbol}")
        return data
        
    except asyncio.TimeoutError:
        print(f"⏱️ Timeout fetching {symbol} from yfinance, using synthetic data")
        return generate_synthetic_data(symbol, days)
    except Exception as e:
        print(f"⚠️ Error fetching {symbol} from yfinance: {e}, using synthetic data")
        return generate_synthetic_data(symbol, days)


def generate_synthetic_data(symbol: str, days: int = DEFAULT_BACKTEST_DAYS) -> pd.DataFrame:
    """Generate synthetic data as fallback."""
    print(f"⚠️ Generating synthetic {symbol} data...")
    
    base_prices = {
        'NIFTY': 25000,
        'BANKNIFTY': 60000,
        'FINNIFTY': 28000,
        'SENSEX': 80000,
        'INDIAVIX': 15
    }
    
    base = base_prices.get(symbol, 25000)
    dates = pd.date_range(end=datetime.now(), periods=days, freq='D')
    returns = np.random.normal(0.0005, 0.012, len(dates))
    prices = base * np.exp(np.cumsum(returns))
    
    df = pd.DataFrame(index=dates)
    df['Open'] = prices * (1 + np.random.normal(0, 0.005, len(dates)))
    df['High'] = df['Open'] * (1 + abs(np.random.normal(0, 0.008, len(dates))))
    df['Low'] = df['Open'] * (1 - abs(np.random.normal(0, 0.008, len(dates))))
    df['Close'] = prices
    df['Volume'] = np.random.randint(100000, 500000, len(dates))
    
    return df


class BacktestEngine:
    def __init__(self, initial_capital: float = 100000):
        self.initial_capital = initial_capital
        self.capital = initial_capital
        self.trades: List[Trade] = []
        self.equity_curve: List[float] = [initial_capital]
        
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
        start_time = time.time()
        
        # Reset state for this strategy
        self.trades = []
        self.capital = self.initial_capital
        self.equity_curve = [self.initial_capital]
        
        # Run strategy function
        signals = strategy_fn(data)
        
        # Simulate trades based on signals
        for idx, (_, signal) in enumerate(signals.iterrows()):
            if signal['action'] == 'buy':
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
        
        execution_time = (time.time() - start_time) * 1000
        result = self.calculate_metrics(strategy_fn.__name__, execution_time)
        return result
    
    def calculate_metrics(self, strategy_name: str, execution_time_ms: float = 0) -> BacktestResult:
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
                trades=[],
                execution_time_ms=execution_time_ms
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
            trades=[asdict(t) for t in closed_trades[:10]],
            execution_time_ms=execution_time_ms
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
        print(f"\n⏱️  Execution:")
        print(f"   Time:              {result.execution_time_ms:.0f}ms")
        if result.timed_out:
            print(f"   ⚠️ TIMED OUT - Partial results")
        print("\n" + "="*60)


# Sample Strategies
def sample_straddle_strategy(data: pd.DataFrame) -> pd.DataFrame:
    """Sample straddle strategy - buys straddle when IV is low"""
    signals = []
    for i in range(len(data)):
        if i % 5 == 0:  # Every 5th day
            signals.append({
                'action': 'buy',
                'price': data.iloc[i]['Close'] if 'Close' in data.columns else data.iloc[i]['close'],
                'quantity': 50,
                'holding_period': 1,
                'return_pct': np.random.normal(0.01, 0.02),
                'pnl': np.random.normal(500, 1000)
            })
    return pd.DataFrame(signals)


def sample_trend_following(data: pd.DataFrame) -> pd.DataFrame:
    """Sample trend following strategy"""
    signals = []
    
    # Handle different column naming conventions
    close_col = 'Close' if 'Close' in data.columns else 'close'
    
    data['sma20'] = data[close_col].rolling(20).mean()
    data['sma50'] = data[close_col].rolling(50).mean()
    
    for i in range(50, len(data)):
        if data.iloc[i]['sma20'] > data.iloc[i]['sma50']:
            signals.append({
                'action': 'buy',
                'price': data.iloc[i][close_col],
                'quantity': 100,
                'holding_period': 3,
                'return_pct': np.random.normal(0.015, 0.025),
                'pnl': np.random.normal(1000, 1500)
            })
    return pd.DataFrame(signals)


async def run_strategy_with_timeout(
    engine: BacktestEngine,
    data: pd.DataFrame,
    strategy_fn: Callable,
    symbol: str,
    timeout_seconds: float = STRATEGY_TIMEOUT_SECONDS
) -> BacktestResult:
    """Run a strategy with timeout protection."""
    
    async def _run():
        return await asyncio.to_thread(engine.run_strategy, data, strategy_fn, symbol)
    
    try:
        result = await asyncio.wait_for(_run(), timeout=timeout_seconds)
        return result
    except asyncio.TimeoutError:
        print(f"⏱️ Strategy {strategy_fn.__name__} timed out after {timeout_seconds}s")
        # Return partial results
        return BacktestResult(
            strategy=strategy_fn.__name__,
            total_trades=0,
            winning_trades=0,
            losing_trades=0,
            win_rate=0,
            total_pnl=0,
            avg_pnl_per_trade=0,
            max_drawdown=0,
            sharpe_ratio=0,
            trades=[],
            execution_time_ms=timeout_seconds * 1000,
            timed_out=True,
            partial=True
        )


async def run_parallel_backtests(
    symbol: str,
    strategies: List[Callable],
    initial_capital: float = 100000,
    days: int = DEFAULT_BACKTEST_DAYS
) -> List[BacktestResult]:
    """Run multiple strategies in parallel with timeout protection."""
    
    print(f"🚀 Starting Parallel Backtest for {symbol}")
    print(f"   Period: Last {days} days")
    print(f"   Capital: ₹{initial_capital:,.2f}")
    print(f"   Strategies: {[s.__name__ for s in strategies]}")
    print()
    
    # Load data once with caching
    data = await load_data_with_cache(symbol, days)
    
    # Create engine
    engine = BacktestEngine(initial_capital=initial_capital)
    
    # Run all strategies in parallel with timeout
    tasks = [
        run_strategy_with_timeout(engine, data, strategy_fn, symbol)
        for strategy_fn in strategies
    ]
    
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    # Handle any exceptions
    processed_results = []
    for i, result in enumerate(results):
        if isinstance(result, Exception):
            print(f"❌ Strategy {strategies[i].__name__} failed: {result}")
            processed_results.append(BacktestResult(
                strategy=strategies[i].__name__,
                total_trades=0,
                winning_trades=0,
                losing_trades=0,
                win_rate=0,
                total_pnl=0,
                avg_pnl_per_trade=0,
                max_drawdown=0,
                sharpe_ratio=0,
                trades=[],
                execution_time_ms=0,
                timed_out=False,
                partial=True
            ))
        else:
            processed_results.append(result)
    
    return processed_results


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description='Backtest trading strategies')
    parser.add_argument('--strategy', choices=['straddle', 'trend', 'both'], default='both',
                       help='Strategy to backtest')
    parser.add_argument('--symbol', default='NIFTY', help='Symbol to trade')
    parser.add_argument('--days', type=int, default=DEFAULT_BACKTEST_DAYS, 
                       help=f'Number of days to backtest (default: {DEFAULT_BACKTEST_DAYS})')
    parser.add_argument('--capital', type=float, default=100000, help='Initial capital')
    parser.add_argument('--output', help='Output JSON file')
    parser.add_argument('--timeout', type=float, default=STRATEGY_TIMEOUT_SECONDS,
                       help=f'Per-strategy timeout in seconds (default: {STRATEGY_TIMEOUT_SECONDS})')
    
    args = parser.parse_args()
    
    # Select strategies
    strategy_map = {
        'straddle': [sample_straddle_strategy],
        'trend': [sample_trend_following],
        'both': [sample_straddle_strategy, sample_trend_following]
    }
    strategies = strategy_map[args.strategy]
    
    # Run backtests
    start_time = time.time()
    results = asyncio.run(run_parallel_backtests(
        symbol=args.symbol,
        strategies=strategies,
        initial_capital=args.capital,
        days=args.days
    ))
    total_time = time.time() - start_time
    
    # Print reports
    for result in results:
        engine = BacktestEngine(initial_capital=args.capital)
        engine.print_report(result)
    
    # Print summary
    print("\n" + "="*60)
    print("📊 OVERALL SUMMARY")
    print("="*60)
    print(f"Total execution time: {total_time:.2f}s")
    print(f"Strategies run: {len(results)}")
    print(f"Successful: {sum(1 for r in results if not r.timed_out and not r.partial)}")
    print(f"Timed out: {sum(1 for r in results if r.timed_out)}")
    print(f"Partial/Failed: {sum(1 for r in results if r.partial and not r.timed_out)}")
    
    total_pnl = sum(r.total_pnl for r in results)
    print(f"\nCombined P&L: ₹{total_pnl:,.2f}")
    print("="*60)
    
    # Save to file if requested
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_data = {
            'timestamp': datetime.now().isoformat(),
            'symbol': args.symbol,
            'days': args.days,
            'capital': args.capital,
            'total_execution_time_sec': total_time,
            'results': [asdict(r) for r in results]
        }
        with open(output_path, 'w') as f:
            json.dump(output_data, f, indent=2, default=str)
        print(f"\n💾 Results saved to: {args.output}")
    
    return results


if __name__ == "__main__":
    main()
