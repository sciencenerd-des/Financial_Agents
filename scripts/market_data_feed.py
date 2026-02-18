#!/usr/bin/env python3
"""
Market Data Feed - Fetch real historical data for backtesting
Supports: Yahoo Finance (free), manual CSV import
"""

import json
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List
import argparse

class MarketDataFeed:
    def __init__(self, data_dir: str = "data/market"):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        
    def fetch_yahoo_finance(self, symbol: str, start: str, end: str) -> Optional[pd.DataFrame]:
        """Fetch data from Yahoo Finance"""
        try:
            import yfinance as yf
        except ImportError:
            print("⚠️  yfinance not installed. Install with: pip install yfinance")
            return None
        
        # Map symbols to Yahoo Finance tickers
        yahoo_symbols = {
            'NIFTY': '^NSEI',
            'BANKNIFTY': '^NSEBANK',
            'FINNIFTY': 'NIFTY_FIN_SERVICE.NS'
        }
        
        yahoo_symbol = yahoo_symbols.get(symbol, symbol)
        
        print(f"📡 Fetching {symbol} from Yahoo Finance...")
        try:
            ticker = yf.Ticker(yahoo_symbol)
            df = ticker.history(start=start, end=end)
            
            if df.empty:
                print(f"   ⚠️  No data returned for {symbol}")
                return None
            
            # Standardize column names
            df = df.rename(columns={
                'Open': 'open',
                'High': 'high',
                'Low': 'low',
                'Close': 'close',
                'Volume': 'volume'
            })
            
            print(f"   ✅ Retrieved {len(df)} rows")
            return df
            
        except Exception as e:
            print(f"   ❌ Error: {e}")
            return None
    
    def load_csv(self, filepath: str) -> Optional[pd.DataFrame]:
        """Load data from CSV file"""
        path = Path(filepath)
        if not path.exists():
            print(f"❌ File not found: {filepath}")
            return None
        
        print(f"📂 Loading {filepath}...")
        try:
            df = pd.read_csv(filepath)
            
            # Detect date column
            date_cols = [c for c in df.columns if 'date' in c.lower()]
            if date_cols:
                df[date_cols[0]] = pd.to_datetime(df[date_cols[0]])
                df.set_index(date_cols[0], inplace=True)
            
            # Standardize column names
            df.columns = [c.lower().strip() for c in df.columns]
            
            print(f"   ✅ Loaded {len(df)} rows")
            return df
            
        except Exception as e:
            print(f"   ❌ Error: {e}")
            return None
    
    def save_data(self, df: pd.DataFrame, symbol: str, source: str):
        """Save data to cache"""
        filepath = self.data_dir / f"{symbol}_{source}_{datetime.now().strftime('%Y%m')}.csv"
        df.to_csv(filepath)
        print(f"   💾 Saved to {filepath}")
    
    def get_data(self, symbol: str, start: str, end: str, 
                 source: str = "yahoo") -> Optional[pd.DataFrame]:
        """Get market data from specified source"""
        
        if source == "yahoo":
            df = self.fetch_yahoo_finance(symbol, start, end)
        elif source == "csv":
            # Look for cached CSV
            cached = list(self.data_dir.glob(f"{symbol}_*.csv"))
            if cached:
                df = self.load_csv(str(cached[0]))
            else:
                print(f"⚠️  No cached data found for {symbol}")
                return None
        else:
            print(f"❌ Unknown source: {source}")
            return None
        
        if df is not None and source == "yahoo":
            self.save_data(df, symbol, source)
        
        return df
    
    def get_sample_data(self, symbol: str, days: int = 30) -> pd.DataFrame:
        """Generate sample data for testing (when real data unavailable)"""
        import numpy as np
        
        print(f"🎲 Generating sample data for {symbol}...")
        
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        dates = pd.date_range(start=start_date, end=end_date, freq='D')
        
        # Base price based on symbol
        base_prices = {
            'NIFTY': 22450,
            'BANKNIFTY': 47800,
            'FINNIFTY': 12300
        }
        base = base_prices.get(symbol, 22000)
        
        # Generate random walk
        np.random.seed(42)
        returns = np.random.normal(0.001, 0.015, len(dates))
        prices = base * np.exp(np.cumsum(returns))
        
        df = pd.DataFrame({
            'open': prices * (1 + np.random.normal(0, 0.002, len(dates))),
            'high': prices * (1 + abs(np.random.normal(0, 0.005, len(dates)))),
            'low': prices * (1 - abs(np.random.normal(0, 0.005, len(dates)))),
            'close': prices,
            'volume': np.random.randint(1000000, 5000000, len(dates))
        }, index=dates)
        
        print(f"   ✅ Generated {len(df)} rows")
        return df

def main():
    parser = argparse.ArgumentParser(description='Market Data Feed')
    parser.add_argument('--symbol', default='NIFTY', help='Symbol to fetch')
    parser.add_argument('--start', help='Start date (YYYY-MM-DD)')
    parser.add_argument('--end', help='End date (YYYY-MM-DD)')
    parser.add_argument('--source', choices=['yahoo', 'csv', 'sample'], 
                       default='yahoo', help='Data source')
    parser.add_argument('--output', help='Output CSV file')
    
    args = parser.parse_args()
    
    # Default dates
    if not args.end:
        args.end = datetime.now().strftime('%Y-%m-%d')
    if not args.start:
        args.start = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
    
    print("📊 Market Data Feed")
    print("=" * 50)
    print(f"Symbol: {args.symbol}")
    print(f"Period: {args.start} to {args.end}")
    print(f"Source: {args.source}")
    print()
    
    feed = MarketDataFeed()
    
    if args.source == 'sample':
        df = feed.get_sample_data(args.symbol)
    else:
        df = feed.get_data(args.symbol, args.start, args.end, args.source)
    
    if df is not None:
        print(f"\n📈 Data Summary:")
        print(f"   Rows: {len(df)}")
        print(f"   Date range: {df.index[0]} to {df.index[-1]}")
        print(f"   Price range: ₹{df['low'].min():.2f} - ₹{df['high'].max():.2f}")
        print(f"   Latest close: ₹{df['close'].iloc[-1]:.2f}")
        
        if args.output:
            df.to_csv(args.output)
            print(f"\n💾 Saved to: {args.output}")
    else:
        print("\n❌ Failed to fetch data")
        return 1
    
    return 0

if __name__ == "__main__":
    import sys
    sys.exit(main())
