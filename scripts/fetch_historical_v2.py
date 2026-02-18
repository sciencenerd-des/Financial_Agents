#!/usr/bin/env python3
"""
Historical Data Fetcher - Multiple Sources
Supports: Alpha Vantage, Yahoo Finance, NSE Direct
"""

import os
import sys
import requests
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path

def fetch_alpha_vantage(symbol: str, api_key: str = None, days: int = 100) -> pd.DataFrame:
    """Fetch from Alpha Vantage (free tier: 25 calls/day)."""
    if not api_key:
        api_key = os.getenv('ALPHA_VANTAGE_API_KEY')
        if not api_key:
            print("❌ Set ALPHA_VANTAGE_API_KEY environment variable")
            return None
    
    # Map symbols
    symbol_map = {
        'NIFTY': '^NSEI',      # NIFTY 50
        'BANKNIFTY': '^NSEBANK',  # Bank Nifty
    }
    av_symbol = symbol_map.get(symbol, symbol)
    
    url = f"https://www.alphavantage.co/query"
    params = {
        'function': 'TIME_SERIES_DAILY',
        'symbol': av_symbol,
        'apikey': api_key,
        'outputsize': 'full' if days > 100 else 'compact'
    }
    
    try:
        print(f"📡 Fetching from Alpha Vantage...")
        response = requests.get(url, params=params, timeout=30)
        data = response.json()
        
        if 'Time Series (Daily)' not in data:
            print(f"❌ API Error: {data.get('Note', data.get('Information', 'Unknown error'))}")
            return None
        
        # Convert to DataFrame
        df = pd.DataFrame.from_dict(data['Time Series (Daily)'], orient='index')
        df.index = pd.to_datetime(df.index)
        df = df.sort_index()
        
        # Rename columns
        df.columns = ['Open', 'High', 'Low', 'Close', 'Volume']
        df = df.astype(float)
        
        # Filter to requested days
        df = df.tail(days)
        
        print(f"✅ Fetched {len(df)} days of {symbol} data")
        return df
        
    except Exception as e:
        print(f"❌ Error: {e}")
        return None


def fetch_nse_direct(symbol: str, days: int = 365) -> pd.DataFrame:
    """Download directly from NSE website (most reliable for Indian indices)."""
    
    symbol_map = {
        'NIFTY': 'NIFTY 50',
        'BANKNIFTY': 'NIFTY BANK',
        'FINNIFTY': 'NIFTY FIN SERVICE'
    }
    nse_symbol = symbol_map.get(symbol, symbol)
    
    # NSE historical data URL
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)
    
    url = "https://www.nseindia.com/api/historical/cm/equity"
    params = {
        'symbol': nse_symbol,
        'series': ['EQ'],
        'from': start_date.strftime('%d-%m-%Y'),
        'to': end_date.strftime('%d-%m-%Y'),
    }
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Accept': 'application/json',
    }
    
    try:
        print(f"📡 Fetching from NSE India...")
        session = requests.Session()
        
        # First visit main page to get cookies
        session.get('https://www.nseindia.com', headers=headers, timeout=10)
        
        # Then fetch data
        response = session.get(url, params=params, headers=headers, timeout=30)
        
        if response.status_code == 200:
            data = response.json()
            if 'data' in data and data['data']:
                df = pd.DataFrame(data['data'])
                print(f"✅ Fetched {len(df)} records from NSE")
                return df
            else:
                print("⚠️ No data returned")
                return None
        else:
            print(f"❌ HTTP {response.status_code}")
            return None
            
    except Exception as e:
        print(f"❌ Error: {e}")
        return None


def generate_sample_data(symbol: str, days: int = 100) -> pd.DataFrame:
    """Generate synthetic data for testing when APIs fail."""
    import numpy as np
    
    print(f"⚠️ Generating synthetic {symbol} data for testing...")
    
    # Base prices for indices
    base_prices = {
        'NIFTY': 25000,
        'BANKNIFTY': 60000,
        'FINNIFTY': 28000
    }
    
    base = base_prices.get(symbol, 25000)
    
    # Generate random walk
    dates = pd.date_range(end=datetime.now(), periods=days, freq='D')
    returns = np.random.normal(0.0005, 0.012, days)  # Mean 0.05% daily, 1.2% volatility
    prices = base * np.exp(np.cumsum(returns))
    
    # Generate OHLC
    df = pd.DataFrame(index=dates)
    df['Close'] = prices
    df['Open'] = df['Close'].shift(1) * (1 + np.random.normal(0, 0.005, days))
    df['High'] = df[['Open', 'Close']].max(axis=1) * (1 + abs(np.random.normal(0, 0.003, days)))
    df['Low'] = df[['Open', 'Close']].min(axis=1) * (1 - abs(np.random.normal(0, 0.003, days)))
    df['Volume'] = np.random.randint(100000, 500000, days)
    
    df = df.dropna()
    print(f"✅ Generated {len(df)} days of synthetic {symbol} data")
    return df


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description='Fetch Indian index historical data')
    parser.add_argument('--symbol', choices=['NIFTY', 'BANKNIFTY', 'FINNIFTY'], 
                       default='NIFTY')
    parser.add_argument('--days', type=int, default=100)
    parser.add_argument('--source', choices=['alphavantage', 'nse', 'sample'], 
                       default='sample')
    parser.add_argument('--output', default='./data')
    
    args = parser.parse_args()
    
    # Fetch data
    if args.source == 'alphavantage':
        data = fetch_alpha_vantage(args.symbol, days=args.days)
    elif args.source == 'nse':
        data = fetch_nse_direct(args.symbol, days=args.days)
    else:
        data = generate_sample_data(args.symbol, days=args.days)
    
    if data is not None:
        print(f"\n📊 Data Summary:")
        print(f"  Records: {len(data)}")
        print(f"  Columns: {list(data.columns)}")
        print(f"\nLatest 3 days:")
        print(data.tail(3))
        
        # Save
        Path(args.output).mkdir(parents=True, exist_ok=True)
        filepath = f"{args.output}/{args.symbol}_{args.source}.csv"
        data.to_csv(filepath)
        print(f"\n💾 Saved to {filepath}")
    else:
        print("\n❌ Failed to fetch data")
