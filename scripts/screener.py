#!/usr/bin/env python3
"""
Real-Time Candlestick Pattern Screener for Intraday Scalping
Scans NIFTY/BANKNIFTY/FINNIFTY for actionable patterns during market hours
"""

import asyncio
import os
import sys
import json
import time
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from dataclasses import asdict

import httpx
import pandas as pd
import yfinance as yf
from dotenv import load_dotenv

# Timezone-aware datetime helper - MUST be after pandas import
def now_ist() -> datetime:
    """Get current time in IST (timezone-aware)"""
    return pd.Timestamp.now(tz='Asia/Kolkata').to_pydatetime()

# Add parent and shared directories to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'shared'))

from candlestick_patterns import CandlestickPatternDetector, PatternSignal
from entry_exit_locator import EntryExitLocator, EntryPlan

# Load environment variables
load_dotenv()

def _read_env_trimmed(name: str) -> Optional[str]:
    """Read env var and normalize blank values to None."""
    value = os.getenv(name)
    if value is None:
        return None
    value = value.strip()
    return value or None


def _resolve_telegram_chat_target() -> Optional[str]:
    """
    Resolve Telegram target with explicit precedence:
    1) TELEGRAM_CHAT_ID
    2) TELEGRAM_USER_ID (legacy fallback)
    """
    return _read_env_trimmed("TELEGRAM_CHAT_ID") or _read_env_trimmed("TELEGRAM_USER_ID")


def _strip_markdown_markers(text: str) -> str:
    """Best-effort Markdown marker cleanup for Telegram plain-text fallback."""
    cleaned = text.replace("**", "")
    cleaned = re.sub(r"`([^`]*)`", r"\1", cleaned)
    cleaned = re.sub(r"_([^_]*)_", r"\1", cleaned)
    cleaned = re.sub(r"\[(.*?)\]\((.*?)\)", r"\1 (\2)", cleaned)
    return cleaned.strip()


# Telegram config (support both legacy TELEGRAM_USER_ID and TELEGRAM_CHAT_ID)
TELEGRAM_BOT_TOKEN = _read_env_trimmed("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_TARGET = _resolve_telegram_chat_target()

# Symbols to scan - now using global market symbols
from market_symbols import get_premarket_research_symbols, get_trading_symbols, MarketRegion

# Primary scanning symbols (India trading + Global research)
SCAN_SYMBOLS = {
    'NIFTY': '^NSEI',
    'BANKNIFTY': '^NSEBANK',
    'FINNIFTY': 'NIFTY_FIN_SERVICE.NS',
    'SENSEX': '^BSESN',
}

# Extended symbol list for comprehensive research
EXTENDED_SYMBOLS = {
    # India
    'NIFTY_IT': '^CNXIT',
    'NIFTY_PHARMA': '^CNXPHARMA',
    'NIFTY_AUTO': '^CNXAUTO',
    'INDIA_VIX': 'INDIAVIX.NS',
    # US
    'SPX': '^GSPC',
    'NDX': '^NDX',
    'VIX': '^VIX',
    # Europe
    'EUROSTOXX50': '^STOXX50E',
    'FTSE100': '^FTSE',
    'DAX': '^GDAXI',
    # Asia
    'NIKKEI': '^N225',
    'HANG_SENG': '^HSI',
}

# Scan intervals (minutes)
SCAN_INTERVAL = 2  # Scan every 2 minutes
PRIME_WINDOW_INTERVAL = 1  # Scan every 1 minute during prime windows

# Market hours (IST)
MARKET_OPEN = "09:15"
MARKET_CLOSE = "15:30"
PRIME_WINDOWS = [
    ("09:30", "10:30"),  # Opening momentum
    ("13:15", "14:15"),  # Afternoon session
    ("14:30", "15:15"),  # Closing moves
]


class PatternScreener:
    """
    Real-time pattern scanner for intraday scalping opportunities
    """
    
    def __init__(self):
        self.detector = CandlestickPatternDetector()
        self.locator = EntryExitLocator()
        self.data_cache: Dict[str, pd.DataFrame] = {}
        self.last_scan: Dict[str, datetime] = {}
        self.signals_sent: Dict[str, datetime] = {}  # Prevent duplicate alerts
        
    async def run(self):
        """Main screener loop"""
        print("🔍 Candlestick Pattern Screener Started")
        print("=" * 60)
        print(f"Symbols: {', '.join(SCAN_SYMBOLS.keys())}")
        print(f"Scan interval: {SCAN_INTERVAL} min (normal), {PRIME_WINDOW_INTERVAL} min (prime)")
        print("-" * 60)
        
        while True:
            try:
                if not self._is_market_open():
                    wait_min = self._minutes_to_market_open()
                    print(f"⏰ Market closed. Waiting {wait_min:.0f} min...")
                    await asyncio.sleep(min(wait_min * 60, 300))  # Max 5 min sleep
                    continue
                
                # Check if near market close
                if self._minutes_to_close() <= 5:
                    print("🔔 Market closing soon - final scan...")
                    await self._scan_all_symbols(final_scan=True)
                    print("✅ Final scan complete. Screener pausing...")
                    await asyncio.sleep(300)  # Sleep 5 min after close
                    continue
                
                # Regular scan
                interval = self._get_scan_interval()
                print(f"\n🔄 Scanning at {datetime.now().strftime('%H:%M:%S')} (interval: {interval}m)")
                
                await self._scan_all_symbols()
                
                print(f"⏳ Waiting {interval} minutes...")
                await asyncio.sleep(interval * 60)
                
            except Exception as e:
                print(f"❌ Error in screener loop: {e}")
                await asyncio.sleep(60)
    
    async def _scan_all_symbols(self, final_scan: bool = False):
        """Scan all configured symbols"""
        tasks = []
        for symbol_name, symbol_code in SCAN_SYMBOLS.items():
            task = self._scan_symbol(symbol_name, symbol_code, final_scan)
            tasks.append(task)
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        total_signals = sum(1 for r in results if isinstance(r, list) and len(r) > 0)
        print(f"📊 Found patterns in {total_signals} symbols")
    
    async def _scan_symbol(self, symbol_name: str, symbol_code: str, 
                          final_scan: bool = False) -> List[Dict]:
        """Scan a single symbol for patterns"""
        try:
            # Fetch data (use cached if recent)
            df = await self._fetch_data(symbol_code)
            if df is None or len(df) < 20:
                return []
            
            self.data_cache[symbol_name] = df
            
            # Detect patterns
            signals = self.detector.detect_all_patterns(df)
            
            # Filter for high-quality signals only
            strong_signals = [s for s in signals if s.strength_score >= 70]
            
            if not strong_signals:
                return []
            
            print(f"  📈 {symbol_name}: {len(strong_signals)} strong patterns")
            
            # Process each signal
            alerts = []
            for signal in strong_signals[:3]:  # Top 3 signals only
                # Check for duplicate alerts (same pattern within 15 min)
                alert_key = f"{symbol_name}_{signal.pattern.value}"
                if alert_key in self.signals_sent:
                    try:
                        time_since = (now_ist() - self.signals_sent[alert_key]).total_seconds() / 60
                        if time_since < 15 and not final_scan:
                            continue
                    except Exception as e:
                        print(f"    ⚠️ Time comparison error: {e}, resetting signal timestamp")
                        # Reset the timestamp if there's an error
                        del self.signals_sent[alert_key]
                
                # Calculate entry plan
                entry = self.locator.calculate_entry(
                    symbol=symbol_name,
                    df=df,
                    pattern_signal=signal,
                    strategy="pattern_scalp"
                )
                
                if entry and entry.risk_reward >= 1.85:
                    alerts.append({
                        'symbol': symbol_name,
                        'pattern': signal,
                        'entry': entry
                    })
                    
                    # Send Telegram alert
                    await self._send_alert(symbol_name, signal, entry, final_scan)
                    self.signals_sent[alert_key] = now_ist()
            
            return alerts
            
        except Exception as e:
            import traceback
            print(f"  ⚠️ Error scanning {symbol_name}: {e}")
            traceback.print_exc()
            return []
    
    async def _fetch_data(self, symbol_code: str) -> Optional[pd.DataFrame]:
        """Fetch OHLCV data from yfinance"""
        try:
            # Use yfinance in thread pool
            loop = asyncio.get_event_loop()
            ticker = yf.Ticker(symbol_code)
            
            df = await loop.run_in_executor(
                None, 
                lambda: ticker.history(period="1d", interval="5m")
            )
            
            if df.empty:
                return None
            
            # Ensure IST timezone
            if df.index.tz is None:
                df.index = df.index.tz_localize('UTC').tz_convert('Asia/Kolkata')
            else:
                df.index = df.index.tz_convert('Asia/Kolkata')
            
            return df
            
        except Exception as e:
            print(f"  ⚠️ Error fetching data for {symbol_code}: {e}")
            return None
    
    async def _send_alert(self, symbol: str, signal: PatternSignal, 
                         entry: EntryPlan, final_scan: bool = False):
        """Send Telegram alert for pattern signal"""
        try:
            if not TELEGRAM_BOT_TOKEN:
                print("  ⚠️ Telegram bot token missing (TELEGRAM_BOT_TOKEN) - alert not sent")
                return

            if not TELEGRAM_CHAT_TARGET:
                print("  ⚠️ Telegram chat target missing (TELEGRAM_CHAT_ID/TELEGRAM_USER_ID) - alert not sent")
                return

            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
            
            # Urgency indicator
            urgency = "🚨" if signal.strength_score >= 85 else "🎯"
            if final_scan:
                urgency = "⏰"
            
            # Pattern emoji
            pattern_emojis = {
                'doji': '⚖️',
                'hammer': '🔨',
                'shooting_star': '⭐',
                'bullish_engulfing': '🟢',
                'bearish_engulfing': '🔴',
                'morning_star': '🌅',
                'evening_star': '🌆',
                'bullish_harami': '🟡',
                'bearish_harami': '🟠',
                'bullish_marubozu': '💚',
                'bearish_marubozu': '❤️',
            }
            emoji = pattern_emojis.get(signal.pattern.value, '🕯️')
            
            message = f"""
{urgency} **PATTERN ALERT - {symbol}**

{emoji} **{signal.pattern.value.replace('_', ' ').title()}**
📊 **Strength:** {signal.strength_score}/100
🎯 **Direction:** {signal.direction.value.title()}

📈 **Trade Levels:**
• Entry: ₹{entry.entry_price}
• Stop: ₹{entry.stop_loss} ({abs(entry.entry_price - entry.stop_loss):.2f} pts)
• Target: ₹{entry.target_price}
• R:R: 1:{entry.risk_reward}

📋 **Context:**
• Trend: {signal.context.get('trend', 'unknown')}
• Volume: {'✅ Above avg' if signal.context.get('volume_confirmed') else '⚪ Normal'}
• ATR: {signal.context.get('atr', 0):.2f}

⏰ Signal valid for {entry.validity_duration_minutes} minutes
{f"⚠️ MARKET CLOSING SOON!" if final_scan else ""}
""".strip()
            
            async with httpx.AsyncClient(timeout=8.0) as client:
                markdown_payload = {
                    "chat_id": TELEGRAM_CHAT_TARGET,
                    "text": message,
                    "parse_mode": "Markdown"
                }
                resp = await client.post(url, json=markdown_payload)

                # Markdown can fail with HTTP 400 parse/entity issues; retry plain text.
                if resp.status_code == 400:
                    fallback_payload = {
                        "chat_id": TELEGRAM_CHAT_TARGET,
                        "text": _strip_markdown_markers(message)
                    }
                    resp = await client.post(url, json=fallback_payload)
                    if resp.status_code == 200:
                        print(f"    ✅ Alert sent (plain text fallback) for {symbol} {signal.pattern.value}")
                        return

                if resp.status_code == 200:
                    print(f"    ✅ Alert sent for {symbol} {signal.pattern.value}")
                else:
                    print(f"    ⚠️ Failed to send alert: {resp.status_code} {resp.text[:140]}")
                        
        except Exception as e:
            print(f"    ⚠️ Error sending Telegram alert: {e}")
    
    def _is_market_open(self) -> bool:
        """Check if market is currently open"""
        ist = pd.Timestamp.now(tz='Asia/Kolkata')
        current_time = ist.strftime('%H:%M')
        
        # Check if weekend
        if ist.weekday() >= 5:  # Saturday=5, Sunday=6
            return False
        
        return MARKET_OPEN <= current_time <= MARKET_CLOSE
    
    def _minutes_to_market_open(self) -> float:
        """Calculate minutes until market opens (timezone-safe IST)"""
        ist = pd.Timestamp.now(tz='Asia/Kolkata')

        # If weekend, calculate to next Monday open in IST
        if ist.weekday() >= 5:
            days_until_monday = 7 - ist.weekday()
            next_open = (ist + timedelta(days=days_until_monday)).replace(hour=9, minute=15, second=0, microsecond=0)
            return max(0, (next_open - ist).total_seconds() / 60)

        current_time = ist.strftime('%H:%M')
        if current_time < MARKET_OPEN:
            open_hour, open_minute = map(int, MARKET_OPEN.split(':'))
            target = ist.replace(hour=open_hour, minute=open_minute, second=0, microsecond=0)
            return max(0, (target - ist).total_seconds() / 60)

        return 0

    def _minutes_to_close(self) -> float:
        """Calculate minutes until market close (timezone-safe IST)"""
        ist = pd.Timestamp.now(tz='Asia/Kolkata')
        close_hour, close_minute = map(int, MARKET_CLOSE.split(':'))
        target = ist.replace(hour=close_hour, minute=close_minute, second=0, microsecond=0)
        return max(0, (target - ist).total_seconds() / 60)
    
    def _get_scan_interval(self) -> int:
        """Get appropriate scan interval based on time of day"""
        ist = pd.Timestamp.now(tz='Asia/Kolkata')
        current_time = ist.strftime('%H:%M')
        
        # Check if in prime window
        for start, end in PRIME_WINDOWS:
            if start <= current_time <= end:
                return PRIME_WINDOW_INTERVAL
        
        return SCAN_INTERVAL
    
    def get_scan_summary(self) -> Dict:
        """Get summary of recent scan activity"""
        return {
            'symbols_tracked': list(SCAN_SYMBOLS.keys()),
            'data_cache_size': len(self.data_cache),
            'signals_sent_today': len(self.signals_sent),
            'last_scan_times': {k: v.isoformat() for k, v in self.last_scan.items()},
            'market_open': self._is_market_open(),
            'minutes_to_close': self._minutes_to_close()
        }


async def run_screener_once(symbols: Optional[List[str]] = None) -> List[Dict]:
    """
    Run screener once and return results (for integration with other scripts)
    
    Args:
        symbols: Optional list of symbol names to scan (default: all)
    
    Returns:
        List of detected pattern signals with entry plans
    """
    screener = PatternScreener()
    
    if symbols:
        symbol_filter = {k: v for k, v in SCAN_SYMBOLS.items() if k in symbols}
    else:
        symbol_filter = SCAN_SYMBOLS
    
    all_results = []
    
    for symbol_name, symbol_code in symbol_filter.items():
        results = await screener._scan_symbol(symbol_name, symbol_code, final_scan=False)
        all_results.extend(results)
    
    return all_results


def run_screener_sync(symbols: Optional[List[str]] = None) -> List[Dict]:
    """Synchronous wrapper for run_screener_once"""
    return asyncio.run(run_screener_once(symbols))


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description='Candlestick Pattern Screener')
    parser.add_argument('--once', action='store_true', 
                       help='Run once and exit (for cron)')
    parser.add_argument('--symbols', nargs='+', 
                       choices=['NIFTY', 'BANKNIFTY', 'FINNIFTY'],
                       help='Specific symbols to scan')
    
    args = parser.parse_args()
    
    if args.once:
        # Run once mode
        print("🔍 Pattern Screener - Single Scan Mode")
        print("=" * 60)
        
        results = run_screener_sync(args.symbols)
        
        print(f"\n📊 Found {len(results)} actionable patterns")
        for r in results:
            print(f"  • {r['symbol']}: {r['pattern'].pattern.value} "
                  f"(strength: {r['pattern'].strength_score}, R:R: 1:{r['entry'].risk_reward})")
    else:
        # Continuous mode
        screener = PatternScreener()
        try:
            asyncio.run(screener.run())
        except KeyboardInterrupt:
            print("\n\n👋 Screener stopped by user")
