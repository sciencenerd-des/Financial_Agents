#!/usr/bin/env python3
"""
Live Market Monitor

Monitors market during trading hours with time-window-aware intervals.
Respects:
- First 10 min after open: AVOID window, snapshots only
- Prime windows: 15-30s checks
- Midday chop: 3-5 min relaxed
- Event overrides: Immediate scan on key triggers
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from shared.time_windows import (
    IST,
    MarketPhase,
    get_check_interval,
    get_time_window,
    get_referee_time_context,
    should_override_check,
    format_time_window_status,
)


async def fetch_market_snapshot() -> dict[str, Any]:
    """Fetch current market snapshot from gateway."""
    import aiohttp
    
    gateway_url = "http://localhost:8000"
    
    try:
        async with aiohttp.ClientSession() as session:
            # Try the health endpoint first to check gateway status
            async with session.get(
                f"{gateway_url}/v1/workflows",
                timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status == 200:
                    return {"status": "ok", "workflows": await resp.json()}
                else:
                    return {"status": "error", "message": f"HTTP {resp.status}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def check_event_triggers(snapshot: dict[str, Any]) -> dict[str, bool]:
    """Check for event-based override conditions."""
    # These would be populated from real market data
    return {
        "price_at_key_level": False,  # Check if price near PDH/PDL, VWAP, OR edges
        "displacement_candle": False,  # Check for large momentum candles
        "spread_worsened": False,  # Check if spread_pct > threshold
        "position_open": False,  # Check if we have active position
    }


async def run_referee(snapshot: dict[str, Any], time_ctx: dict) -> dict[str, Any]:
    """Run live referee workflow on snapshot."""
    from workflows.process_workflows import ProcessWorkflowRunner
    from shared.runtime import get_llm_client, get_memory_store
    
    try:
        llm = get_llm_client()
        memory_store = get_memory_store()
        runner = ProcessWorkflowRunner(llm, memory_store)
        
        # Format snapshot for referee
        snapshot_text = json.dumps({
            "time_context": time_ctx,
            "market_data": snapshot,
        }, indent=2)
        
        result = await runner.run_live_referee(snapshot_text)
        return result
    except Exception as e:
        return {"error": str(e), "status": "error"}


async def monitor_loop(
    dry_run: bool = False,
    verbose: bool = False,
    once: bool = False,
) -> None:
    """Main monitoring loop."""
    
    print("=" * 60)
    print("LIVE MARKET MONITOR")
    print("=" * 60)
    
    iteration = 0
    
    while True:
        iteration += 1
        now = datetime.now(IST)
        
        # Get time window
        window = get_time_window()
        time_ctx = get_referee_time_context()
        
        # Print status
        if verbose or iteration == 1:
            print(f"\n[{now.strftime('%H:%M:%S')}] Iteration #{iteration}")
            print(format_time_window_status())
        
        # Skip if not trading hours
        if window.phase in (MarketPhase.PRE_MARKET, MarketPhase.POST_MARKET, MarketPhase.WEEKEND):
            if verbose:
                print(f"  → Outside trading hours, sleeping 60s")
            if once:
                break
            await asyncio.sleep(60)
            continue
        
        # Fetch snapshot
        if not dry_run:
            snapshot = await fetch_market_snapshot()
            if verbose:
                print(f"  → Snapshot: {snapshot.get('status', 'ok')}")
        else:
            snapshot = {"status": "dry_run", "note": "No data fetched in dry-run mode"}
            if verbose:
                print(f"  → Dry run, no snapshot")
        
        # Check for event triggers
        triggers = check_event_triggers(snapshot)
        should_scan, reason = should_override_check(**triggers)
        
        if should_scan and verbose:
            print(f"  → OVERRIDE: {reason}")
        
        # Run referee if time_ok or override
        if window.time_ok or should_scan:
            if dry_run:
                if verbose:
                    print(f"  → Would run referee (time_ok={window.time_ok})")
                    print(f"  → Time context: {json.dumps(time_ctx, indent=2)}")
            else:
                result = await run_referee(snapshot, time_ctx)
                action = result.get("json", {}).get("action", "UNKNOWN")
                if verbose or action == "CONSIDER":
                    print(f"  → Referee: {action}")
                    if action == "CONSIDER":
                        brief = result.get("human_brief", "")
                        print(f"  → BRIEF: {brief[:200]}...")
        else:
            if verbose:
                print(f"  → Skipping referee (time_ok={window.time_ok}, no override)")
        
        if once:
            break
        
        # Sleep for appropriate interval
        interval = get_check_interval()
        if verbose:
            print(f"  → Sleeping {interval}s...")
        await asyncio.sleep(interval)


def main() -> None:
    parser = argparse.ArgumentParser(description="Live market monitor with time-window-aware intervals")
    parser.add_argument("--dry-run", action="store_true", help="Don't fetch data or run referee")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")
    parser.add_argument("--once", action="store_true", help="Run once and exit")
    args = parser.parse_args()
    
    try:
        asyncio.run(monitor_loop(
            dry_run=args.dry_run,
            verbose=args.verbose,
            once=args.once,
        ))
    except KeyboardInterrupt:
        print("\n\nMonitor stopped by user.")


if __name__ == "__main__":
    main()
