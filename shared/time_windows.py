"""
Time Window Helper for Live Trading

Market hours: 9:15 AM - 3:30 PM IST

Rules:
- First 10 min after open (9:15-9:25): AVOID window - time_ok = False
- Prime windows (9:25-12:00, 14:00-15:30): time_ok = True
- Midday chop (12:00-14:00): Relaxed - time_ok = True but lower priority
- Last 30 min (15:00-15:30): Prime window with tighter checks
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timezone
from enum import Enum
from typing import Literal
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Calcutta")


class MarketPhase(str, Enum):
    PRE_MARKET = "pre_market"
    AVOID_WINDOW = "avoid_window"  # First 10 min after open
    PRIME_MORNING = "prime_morning"  # 9:25 - 12:00
    MIDDAY_CHOP = "midday_chop"  # 12:00 - 14:00
    PRIME_AFTERNOON = "prime_afternoon"  # 14:00 - 15:30
    LAST_HOUR = "last_hour"  # 14:30 - 15:30
    POST_MARKET = "post_market"
    WEEKEND = "weekend"


@dataclass(frozen=True)
class TimeWindow:
    phase: MarketPhase
    time_ok: bool
    check_interval_seconds: int
    description: str
    is_prime: bool
    is_avoid: bool


def get_market_phase(dt: datetime | None = None) -> MarketPhase:
    """Get current market phase for IST timezone."""
    if dt is None:
        dt = datetime.now(IST)
    elif dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)

    # Weekend check
    if dt.weekday() >= 5:  # Saturday = 5, Sunday = 6
        return MarketPhase.WEEKEND

    t = dt.time()

    # Market phases (all times IST)
    if time(9, 0) <= t < time(9, 15):
        return MarketPhase.PRE_MARKET
    elif time(9, 15) <= t < time(9, 25):
        return MarketPhase.AVOID_WINDOW
    elif time(9, 25) <= t < time(12, 0):
        return MarketPhase.PRIME_MORNING
    elif time(12, 0) <= t < time(14, 0):
        return MarketPhase.MIDDAY_CHOP
    elif time(14, 0) <= t < time(15, 30):
        return MarketPhase.PRIME_AFTERNOON
    elif time(15, 30) <= t < time(16, 0):
        return MarketPhase.POST_MARKET
    else:
        return MarketPhase.POST_MARKET


def get_time_window(dt: datetime | None = None) -> TimeWindow:
    """Get time window with all trading parameters."""
    phase = get_market_phase(dt)

    windows = {
        MarketPhase.PRE_MARKET: TimeWindow(
            phase=phase,
            time_ok=False,
            check_interval_seconds=300,  # 5 min
            description="Pre-market: Prepare, no trading",
            is_prime=False,
            is_avoid=False,
        ),
        MarketPhase.AVOID_WINDOW: TimeWindow(
            phase=phase,
            time_ok=False,
            check_interval_seconds=60,  # 1 min snapshots only
            description="AVOID: First 10 min, map levels/spreads only",
            is_prime=False,
            is_avoid=True,
        ),
        MarketPhase.PRIME_MORNING: TimeWindow(
            phase=phase,
            time_ok=True,
            check_interval_seconds=30,  # 30s checks
            description="Prime morning: Active trading window",
            is_prime=True,
            is_avoid=False,
        ),
        MarketPhase.MIDDAY_CHOP: TimeWindow(
            phase=phase,
            time_ok=True,
            check_interval_seconds=180,  # 3 min relaxed
            description="Midday chop: Relaxed checks, watch key levels",
            is_prime=False,
            is_avoid=False,
        ),
        MarketPhase.PRIME_AFTERNOON: TimeWindow(
            phase=phase,
            time_ok=True,
            check_interval_seconds=15,  # 15s tight checks
            description="Prime afternoon: Tight checks, active trading",
            is_prime=True,
            is_avoid=False,
        ),
        MarketPhase.POST_MARKET: TimeWindow(
            phase=phase,
            time_ok=False,
            check_interval_seconds=300,  # 5 min
            description="Post-market: Review and journal",
            is_prime=False,
            is_avoid=False,
        ),
        MarketPhase.WEEKEND: TimeWindow(
            phase=phase,
            time_ok=False,
            check_interval_seconds=3600,  # 1 hour
            description="Weekend: No trading",
            is_prime=False,
            is_avoid=False,
        ),
    }

    return windows[phase]


def check_time_ok(dt: datetime | None = None) -> bool:
    """Simple check: Is it a good time to trade?"""
    return get_time_window(dt).time_ok


def get_check_interval(dt: datetime | None = None) -> int:
    """Get recommended check interval in seconds."""
    return get_time_window(dt).check_interval_seconds


def should_override_check(
    price_at_key_level: bool = False,
    displacement_candle: bool = False,
    spread_worsened: bool = False,
    position_open: bool = False,
    dt: datetime | None = None,
) -> tuple[bool, str]:
    """
    Check if we should override normal timing for immediate scan.

    Returns (should_scan_now, reason).
    """
    window = get_time_window(dt)

    # During avoid window, still check for events but don't trade
    if window.is_avoid:
        if position_open:
            return True, "Position open - monitor even in avoid window"
        if price_at_key_level:
            return True, "Price at key level - snapshot only (no trade in avoid window)"
        return False, "Avoid window - no override"

    # Event-based overrides
    if position_open:
        return True, "Position open - check every 10-15s"

    if price_at_key_level:
        return True, "Price at key level - immediate scan"

    if displacement_candle:
        return True, "Displacement candle - trigger_ok gate"

    if spread_worsened:
        return True, "Spread worsened - liquidity check"

    return False, "No override needed"


def format_time_window_status(dt: datetime | None = None) -> str:
    """Human-readable status for logging/display."""
    window = get_time_window(dt)
    now = datetime.now(IST) if dt is None else dt

    lines = [
        f"Time: {now.strftime('%H:%M:%S IST')}",
        f"Phase: {window.phase.value}",
        f"time_ok: {window.time_ok}",
        f"Interval: {window.check_interval_seconds}s",
        f"Status: {window.description}",
    ]

    return " | ".join(lines)


# Convenience function for live_referee workflow
def get_referee_time_context(dt: datetime | None = None) -> dict:
    """Get time context for live_referee workflow input."""
    window = get_time_window(dt)
    now = datetime.now(IST) if dt is None else dt

    return {
        "timestamp_ist": now.isoformat(),
        "market_phase": window.phase.value,
        "time_ok": window.time_ok,
        "is_prime_window": window.is_prime,
        "is_avoid_window": window.is_avoid,
        "recommended_check_interval_s": window.check_interval_seconds,
        "description": window.description,
    }
