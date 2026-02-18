#!/usr/bin/env python3
"""
NIFTY/BANKNIFTY Historical Data Fetcher
Uses NSE India official data (nsepython) instead of unreliable yfinance
"""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
import pandas as pd

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

def fetch_nifty_historical(days: int = 365) -> pd.DataFrame:
    """Fetch NIFTY 50 historical data from NSE."""
    try:
        from nsepython import index_history
        
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        # Format dates as required by nsepython
        start_str = start_date.strftime('%d-%m-%Y')
        end_str = end_date.strftime('%d-%m-%Y')
        
        # Fetch data
        data = index_history('NIFTY 50', start_str, end_str)
        
        if data is None or data.empty:
            print("⚠️ No data returned from NSE")
            return None
            
        # Rename columns to standard format
        data = data.rename(columns={
            'HistoricalDate': 'Date',
            'OPEN': 'Open',
            'HIGH': 'High',
            'LOW': 'Low',
            'CLOSE': 'Close',
            'VOLUME': 'Volume'
        })
        
        # Convert Date column
        data['Date'] = pd.to_datetime(data['Date'])
        data = data.set_index('Date')
        
        print(f"✅ Fetched {len(data)} days of NIFTY data")
        return data
        
    except Exception as e:
        print(f"❌ Error fetching NIFTY data: {e}")
        return None


def fetch_banknifty_historical(days: int = 365) -> pd.DataFrame:
    """Fetch BANKNIFTY historical data from NSE."""
    try:
        from nsepython import index_history
        
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        start_str = start_date.strftime('%d-%m-%Y')
        end_str = end_date.strftime('%d-%m-%Y')
        
        data = index_history('NIFTY BANK', start_str, end_str)
        
        if data is None or data.empty:
            print("⚠️ No data returned from NSE")
            return None
            
        data = data.rename(columns={
            'HistoricalDate': 'Date',
            'OPEN': 'Open',
            'HIGH': 'High',
            'LOW': 'Low',
            'CLOSE': 'Close',
            'VOLUME': 'Volume'
        })
        
        data['Date'] = pd.to_datetime(data['Date'])
        data = data.set_index('Date')
        
        print(f"✅ Fetched {len(data)} days of BANKNIFTY data")
        return data
        
    except Exception as e:
        print(f"❌ Error fetching BANKNIFTY data: {e}")
        return None


def fetch_finnifty_historical(days: int = 365) -> pd.DataFrame:
    """Fetch FINNIFTY historical data from NSE."""
    try:
        from nsepython import index_history
        
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        start_str = start_date.strftime('%d-%m-%Y')
        end_str = end_date.strftime('%d-%m-%Y')
        
        data = index_history('NIFTY FIN SERVICE', start_str, end_str)
        
        if data is None or data.empty:
            print("⚠️ No data returned from NSE")
            return None
            
        data = data.rename(columns={
            'HistoricalDate': 'Date',
            'OPEN': 'Open',
            'HIGH': 'High',
            'LOW': 'Low',
            'CLOSE': 'Close',
            'VOLUME': 'Volume'
        })
        
        data['Date'] = pd.to_datetime(data['Date'])
        data = data.set_index('Date')
        
        print(f"✅ Fetched {len(data)} days of FINNIFTY data")
        return data
        
    except Exception as e:
        print(f"❌ Error fetching FINNIFTY data: {e}")
        return None


def save_to_csv(data: pd.DataFrame, symbol: str, output_dir: str = './data'):
    """Save data to CSV."""
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    filepath = f"{output_dir}/{symbol}_historical.csv"
    data.to_csv(filepath)
    print(f"💾 Saved to {filepath}")


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description='Fetch Indian index historical data')
    parser.add_argument('--symbol', choices=['NIFTY', 'BANKNIFTY', 'FINNIFTY'], 
                       default='NIFTY', help='Index symbol')
    parser.add_argument('--days', type=int, default=365, help='Number of days of data')
    parser.add_argument('--output', default='./data', help='Output directory')
    
    args = parser.parse_args()
    
    fetchers = {
        'NIFTY': fetch_nifty_historical,
        'BANKNIFTY': fetch_banknifty_historical,
        'FINNIFTY': fetch_finnifty_historical
    }
    
    data = fetchers[args.symbol](args.days)
    
    if data is not None:
        print(f"\n📊 Data Summary:")
        print(f"  Date range: {data.index[0].date()} to {data.index[-1].date()}")
        print(f"  Records: {len(data)}")
        print(f"\nLatest data:")
        print(data.tail())
        
        save_to_csv(data, args.symbol, args.output)
    else:
        print("\n❌ Failed to fetch data. Try:")
        print("  1. Check internet connection")
        print("  2. Install nsepython: pip install nsepython")
        print("  3. NSE may be down for maintenance")
