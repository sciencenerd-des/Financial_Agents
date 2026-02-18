#!/usr/bin/env python3
"""Simplified live monitor - just reports time window status."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from shared.time_windows import get_time_window, format_time_window_status, get_referee_time_context
from datetime import datetime
import pytz

IST = pytz.timezone('Asia/Kolkata')
now = datetime.now(IST)
window = get_time_window()
ctx = get_referee_time_context()

print("=" * 60)
print(f"LIVE MARKET MONITOR - {now.strftime('%H:%M:%S')} IST")
print("=" * 60)
print(format_time_window_status())
print(f"\nTime Context:")
print(f"  time_ok: {ctx.get('time_ok')}")
print(f"  phase: {ctx.get('market_phase')}")
print(f"  interval_seconds: {ctx.get('interval_seconds')}")
print(f"\nStatus: {'ACTIVE - Monitoring' if window.time_ok else 'PAUSED - Outside trading window'}")
