#!/usr/bin/env python3
"""
Entry/Exit Signal Locator for Intraday Scalping
Calculates precise entry points, stop-losses, and targets with R:R optimization
"""

import numpy as np
import pandas as pd
from dataclasses import dataclass
from typing import Optional, List, Dict, Tuple, Any
from datetime import datetime, time as dt_time
from enum import Enum
import logging

from candlestick_patterns import PatternSignal, PatternType, TrendDirection

logger = logging.getLogger(__name__)


class ExitReason(Enum):
    """Reason for trade exit"""
    TARGET_HIT = "target_hit"
    STOP_LOSS = "stop_loss"
    TRAILING_STOP = "trailing_stop"
    TIME_EXIT = "time_exit"
    MANUAL = "manual"
    PATTERN_REVERSAL = "pattern_reversal"


@dataclass
class EntryPlan:
    """Comprehensive entry plan for a trade"""
    symbol: str
    entry_price: float
    stop_loss: float
    target_price: float
    quantity: int
    risk_per_trade: float
    risk_reward: float
    pattern_signal: Optional[PatternSignal]
    strategy: str
    confidence: float
    
    # Entry conditions
    entry_conditions: List[str]
    confirmation_required: List[str]
    
    # Risk management
    max_hold_time_minutes: int
    trailing_stop_activation: Optional[float]  # Price level to activate trailing
    trailing_stop_distance: Optional[float]     # ATR-based distance
    
    # Metadata
    timestamp: datetime
    validity_duration_minutes: int = 5


@dataclass
class ExitPlan:
    """Exit plan for an open position"""
    trade_id: str
    current_price: float
    unrealized_pnl: float
    pnl_percent: float
    
    # Exit levels
    stop_loss: float
    target: float
    trailing_stop: Optional[float]
    
    # Exit recommendations
    should_exit: bool
    exit_reason: Optional[ExitReason]
    exit_price: Optional[float]
    exit_immediately: bool
    
    # Time-based exit
    time_to_close_minutes: Optional[float]
    time_exit_warning: bool
    
    # Pattern-based exit
    opposing_pattern_detected: Optional[PatternSignal]
    
    # Risk metrics
    risk_remaining: float  # Distance to stop as % of entry
    reward_remaining: float  # Distance to target as % of entry
    r_multiple_current: float  # Current R multiple


@dataclass
class TradeResult:
    """Result of a completed trade"""
    trade_id: str
    entry_plan: EntryPlan
    exit_plan: ExitPlan
    entry_time: datetime
    exit_time: datetime
    duration_minutes: float
    final_pnl: float
    final_pnl_percent: float
    exit_reason: ExitReason
    r_multiple: float
    max_favorable_excursion: float  # Best price reached
    max_adverse_excursion: float    # Worst price reached


class EntryExitLocator:
    """
    Calculates entry and exit levels for intraday scalping trades
    Optimized for NIFTY/BANKNIFTY/FINNIFTY options
    """
    
    # Market timing (IST)
    MARKET_OPEN = dt_time(9, 15)
    MARKET_CLOSE = dt_time(15, 30)
    SQUARE_OFF_TIME = dt_time(15, 15)  # Start squaring off
    NO_NEW_POSITIONS_AFTER = dt_time(15, 0)
    
    # Prime trading windows
    OPENING_RANGE_END = dt_time(9, 30)
    MORNING_SESSION_END = dt_time(11, 30)
    AFTERNOON_SESSION_START = dt_time(13, 15)
    
    def __init__(self,
                 default_risk_reward: float = 1.85,
                 max_risk_per_trade_percent: float = 1.0,
                 atr_multiplier_stop: float = 1.5,
                 atr_multiplier_target: float = 2.78,  # 1.5 * 1.85
                 trailing_stop_atr_multiple: float = 1.0,
                 timezone: str = 'Asia/Kolkata'):
        
        self.default_risk_reward = default_risk_reward
        self.max_risk_per_trade_percent = max_risk_per_trade_percent
        self.atr_multiplier_stop = atr_multiplier_stop
        self.atr_multiplier_target = atr_multiplier_target
        self.trailing_stop_atr_multiple = trailing_stop_atr_multiple
        self.timezone = timezone
        
        # Track active trades for trailing stop management
        self.active_trades: Dict[str, Dict] = {}
    
    def calculate_entry(self,
                       symbol: str,
                       df: pd.DataFrame,
                       pattern_signal: Optional[PatternSignal] = None,
                       strategy: str = "scalp",
                       capital: float = 100000,
                       confidence_override: Optional[float] = None) -> Optional[EntryPlan]:
        """
        Calculate comprehensive entry plan
        
        Args:
            symbol: Trading symbol
            df: OHLCV dataframe
            pattern_signal: Optional candlestick pattern signal
            strategy: Strategy name
            capital: Available capital
            confidence_override: Override pattern confidence
        
        Returns:
            EntryPlan if valid entry, None otherwise
        """
        if len(df) < 5:
            return None
        
        current_price = df['Close'].iloc[-1]
        current_time = pd.Timestamp.now(tz=self.timezone)
        
        # Check market hours
        if not self._is_valid_entry_time(current_time):
            return None
        
        # Calculate ATR
        atr = self._calculate_atr(df)
        
        # Determine direction and base levels
        if pattern_signal:
            direction = pattern_signal.direction
            base_entry = pattern_signal.entry_price
            base_stop = pattern_signal.stop_loss
            base_target = pattern_signal.target_price
            confidence = confidence_override or pattern_signal.confidence
            pattern = pattern_signal.pattern
        else:
            # No pattern - use ATR-based levels
            direction = self._determine_direction(df)
            base_entry = current_price
            
            if direction in [TrendDirection.BULLISH, TrendDirection.STRONG_BULLISH]:
                base_stop = current_price - (atr * self.atr_multiplier_stop)
                risk = current_price - base_stop
                base_target = current_price + (risk * self.default_risk_reward)
            else:
                base_stop = current_price + (atr * self.atr_multiplier_stop)
                risk = base_stop - current_price
                base_target = current_price - (risk * self.default_risk_reward)
            
            confidence = confidence_override or 0.65
            pattern = None
        
        # Adjust for strategy type
        entry, stop, target = self._adjust_for_strategy(
            base_entry, base_stop, base_target, strategy, direction, df
        )
        
        # Validate R:R meets minimum
        risk = abs(entry - stop)
        reward = abs(target - entry)
        rr = reward / risk if risk > 0 else 0
        
        if rr < self.default_risk_reward:
            # Try to extend target to meet minimum R:R
            if direction in [TrendDirection.BULLISH, TrendDirection.STRONG_BULLISH]:
                target = entry + (risk * self.default_risk_reward)
            else:
                target = entry - (risk * self.default_risk_reward)
            reward = abs(target - entry)
            rr = reward / risk if risk > 0 else 0
        
        # Calculate position size based on risk
        max_risk_amount = capital * (self.max_risk_per_trade_percent / 100)
        quantity = int(max_risk_amount / risk) if risk > 0 else 0
        
        # Minimum quantity check (for options, usually lot size)
        min_quantity = self._get_lot_size(symbol)
        quantity = max(quantity, min_quantity)
        quantity = (quantity // min_quantity) * min_quantity  # Round to lot size
        
        # Recalculate actual risk
        actual_risk = risk * quantity
        
        # Build entry conditions
        conditions = self._build_entry_conditions(pattern_signal, strategy, direction)
        
        # Calculate max hold time based on time of day
        max_hold = self._calculate_max_hold_time(current_time)
        
        # Trailing stop activation (at 1R profit)
        trailing_activation = entry + risk if direction in [TrendDirection.BULLISH, TrendDirection.STRONG_BULLISH] else entry - risk
        trailing_distance = atr * self.trailing_stop_atr_multiple
        
        return EntryPlan(
            symbol=symbol,
            entry_price=round(entry, 2),
            stop_loss=round(stop, 2),
            target_price=round(target, 2),
            quantity=quantity,
            risk_per_trade=round(actual_risk, 2),
            risk_reward=round(rr, 2),
            pattern_signal=pattern_signal,
            strategy=strategy,
            confidence=confidence,
            entry_conditions=conditions['conditions'],
            confirmation_required=conditions['confirmations'],
            max_hold_time_minutes=max_hold,
            trailing_stop_activation=round(trailing_activation, 2),
            trailing_stop_distance=round(trailing_distance, 2),
            timestamp=current_time,
            validity_duration_minutes=5
        )
    
    def calculate_exit(self,
                      trade_id: str,
                      entry_plan: EntryPlan,
                      current_price: float,
                      df: pd.DataFrame,
                      entry_time: datetime,
                      high_since_entry: float,
                      low_since_entry: float,
                      pattern_scanner=None) -> ExitPlan:
        """
        Calculate exit recommendations for an open position
        
        Args:
            trade_id: Unique trade identifier
            entry_plan: Original entry plan
            current_price: Current market price
            df: Recent OHLCV data
            entry_time: When trade was entered
            high_since_entry: Highest price since entry
            low_since_entry: Lowest price since entry
            pattern_scanner: Optional pattern detector for reversal signals
        
        Returns:
            ExitPlan with recommendations
        """
        current_time = pd.Timestamp.now(tz=self.timezone)
        
        # Calculate P&L
        is_long = entry_plan.pattern_signal.direction in [TrendDirection.BULLISH, TrendDirection.STRONG_BULLISH] if entry_plan.pattern_signal else True
        
        if is_long:
            unrealized_pnl = (current_price - entry_plan.entry_price) * entry_plan.quantity
            pnl_percent = (current_price - entry_plan.entry_price) / entry_plan.entry_price * 100
        else:
            unrealized_pnl = (entry_plan.entry_price - current_price) * entry_plan.quantity
            pnl_percent = (entry_plan.entry_price - current_price) / entry_plan.entry_price * 100
        
        # Calculate R multiple
        risk = abs(entry_plan.entry_price - entry_plan.stop_loss)
        r_multiple = unrealized_pnl / (risk * entry_plan.quantity) if risk > 0 else 0
        
        # Initialize exit variables
        should_exit = False
        exit_reason = None
        exit_price = None
        exit_immediately = False
        trailing_stop = None
        
        # Check time-based exit
        time_to_close = self._minutes_to_market_close(current_time)
        time_exit_warning = time_to_close <= 15  # Warning at 15 min before close
        
        if time_to_close <= 5:  # Force exit 5 min before close
            should_exit = True
            exit_reason = ExitReason.TIME_EXIT
            exit_price = current_price
            exit_immediately = True
        
        # Check target hit
        if is_long:
            if current_price >= entry_plan.target_price:
                should_exit = True
                exit_reason = ExitReason.TARGET_HIT
                exit_price = entry_plan.target_price
                exit_immediately = True
        else:
            if current_price <= entry_plan.target_price:
                should_exit = True
                exit_reason = ExitReason.TARGET_HIT
                exit_price = entry_plan.target_price
                exit_immediately = True
        
        # Check stop loss
        if is_long:
            if current_price <= entry_plan.stop_loss:
                should_exit = True
                exit_reason = ExitReason.STOP_LOSS
                exit_price = entry_plan.stop_loss
                exit_immediately = True
        else:
            if current_price >= entry_plan.stop_loss:
                should_exit = True
                exit_reason = ExitReason.STOP_LOSS
                exit_price = entry_plan.stop_loss
                exit_immediately = True
        
        # Check trailing stop
        if not should_exit:
            trailing_stop = self._calculate_trailing_stop(
                entry_plan, current_price, high_since_entry, low_since_entry, is_long
            )
            
            if trailing_stop:
                if is_long and current_price <= trailing_stop:
                    should_exit = True
                    exit_reason = ExitReason.TRAILING_STOP
                    exit_price = trailing_stop
                    exit_immediately = True
                elif not is_long and current_price >= trailing_stop:
                    should_exit = True
                    exit_reason = ExitReason.TRAILING_STOP
                    exit_price = trailing_stop
                    exit_immediately = True
        
        # Check for opposing pattern (only if in profit or small loss)
        opposing_pattern = None
        if pattern_scanner and not should_exit and abs(r_multiple) < 1:
            opposing_pattern = pattern_scanner.detect_latest(df)
            if opposing_pattern and self._is_opposing_pattern(opposing_pattern, is_long):
                # Opposing pattern detected
                if r_multiple > 0.3:  # In decent profit, take it
                    should_exit = True
                    exit_reason = ExitReason.PATTERN_REVERSAL
                    exit_price = current_price
                    exit_immediately = False  # Can wait for better fill
        
        # Calculate remaining risk/reward
        if is_long:
            risk_remaining = (current_price - entry_plan.stop_loss) / entry_plan.entry_price * 100
            reward_remaining = (entry_plan.target_price - current_price) / entry_plan.entry_price * 100
        else:
            risk_remaining = (entry_plan.stop_loss - current_price) / entry_plan.entry_price * 100
            reward_remaining = (current_price - entry_plan.target_price) / entry_plan.entry_price * 100
        
        return ExitPlan(
            trade_id=trade_id,
            current_price=current_price,
            unrealized_pnl=round(unrealized_pnl, 2),
            pnl_percent=round(pnl_percent, 2),
            stop_loss=entry_plan.stop_loss,
            target=entry_plan.target_price,
            trailing_stop=round(trailing_stop, 2) if trailing_stop else None,
            should_exit=should_exit,
            exit_reason=exit_reason,
            exit_price=round(exit_price, 2) if exit_price else None,
            exit_immediately=exit_immediately,
            time_to_close_minutes=time_to_close,
            time_exit_warning=time_exit_warning,
            opposing_pattern_detected=opposing_pattern,
            risk_remaining=round(risk_remaining, 2),
            reward_remaining=round(reward_remaining, 2),
            r_multiple_current=round(r_multiple, 2)
        )
    
    def _calculate_atr(self, df: pd.DataFrame, period: int = 14) -> float:
        """Calculate Average True Range"""
        if len(df) < 2:
            return df['High'].iloc[-1] - df['Low'].iloc[-1] if len(df) > 0 else 10
        
        highs = df['High'].values
        lows = df['Low'].values
        closes = df['Close'].values
        
        tr1 = highs[1:] - lows[1:]
        tr2 = np.abs(highs[1:] - closes[:-1])
        tr3 = np.abs(lows[1:] - closes[:-1])
        
        tr = np.maximum(np.maximum(tr1, tr2), tr3)
        return float(np.mean(tr[-period:])) if len(tr) >= period else float(np.mean(tr))
    
    def _is_valid_entry_time(self, current_time: datetime) -> bool:
        """Check if current time is valid for new entries"""
        t = current_time.time()
        
        # Market hours check
        if t < self.MARKET_OPEN or t > self.NO_NEW_POSITIONS_AFTER:
            return False
        
        # Avoid first 5 minutes (opening volatility)
        if self.MARKET_OPEN <= t <= self.OPENING_RANGE_END:
            return False
        
        return True
    
    def _determine_direction(self, df: pd.DataFrame) -> TrendDirection:
        """Determine trend direction from recent price action"""
        if len(df) < 10:
            return TrendDirection.NEUTRAL
        
        # Use EMA slope
        ema_fast = df['Close'].ewm(span=5).mean().iloc[-1]
        ema_slow = df['Close'].ewm(span=10).mean().iloc[-1]
        
        if ema_fast > ema_slow * 1.002:
            return TrendDirection.BULLISH
        elif ema_fast < ema_slow * 0.998:
            return TrendDirection.BEARISH
        return TrendDirection.NEUTRAL
    
    def _adjust_for_strategy(self, entry: float, stop: float, target: float,
                             strategy: str, direction: TrendDirection,
                             df: pd.DataFrame) -> Tuple[float, float, float]:
        """Adjust levels based on specific strategy requirements"""
        
        if strategy == "opening_range_breakout":
            # Tighter stops for opening range
            if direction in [TrendDirection.BULLISH, TrendDirection.STRONG_BULLISH]:
                stop = entry - (entry - stop) * 0.7  # Tighter stop
            else:
                stop = entry + (stop - entry) * 0.7
                
        elif strategy == "vwap_bounce":
            # Use VWAP as reference
            if 'VWAP' in df.columns:
                vwap = df['VWAP'].iloc[-1]
                if direction in [TrendDirection.BULLISH, TrendDirection.STRONG_BULLISH]:
                    stop = min(stop, vwap * 0.995)
                else:
                    stop = max(stop, vwap * 1.005)
                    
        elif strategy in ["short_straddle", "short_strangle"]:
            # Wider stops for volatility strategies
            if direction in [TrendDirection.BULLISH, TrendDirection.STRONG_BULLISH]:
                stop = entry - (entry - stop) * 1.3
            else:
                stop = entry + (stop - entry) * 1.3
        
        return entry, stop, target
    
    def _get_lot_size(self, symbol: str) -> int:
        """Get lot size for symbol (simplified - should query from exchange)"""
        lot_sizes = {
            'NIFTY': 75,
            'BANKNIFTY': 30,
            'FINNIFTY': 65,
        }
        
        # Extract base symbol
        base = symbol.replace('CE', '').replace('PE', '').replace('FUT', '')
        for key in lot_sizes:
            if key in base.upper():
                return lot_sizes[key]
        
        return 1  # Default
    
    def _build_entry_conditions(self, pattern: Optional[PatternSignal], 
                                strategy: str, direction: TrendDirection) -> Dict:
        """Build list of entry conditions and confirmations needed"""
        conditions = []
        confirmations = []
        
        if pattern:
            conditions.append(f"Pattern: {pattern.pattern.value}")
            conditions.append(f"Strength: {pattern.strength_score}/100")
            if pattern.context.get('volume_confirmed'):
                conditions.append("Volume confirmed")
            if pattern.context.get('near_support') or pattern.context.get('near_resistance'):
                conditions.append("Near key level")
        
        conditions.append(f"Strategy: {strategy}")
        conditions.append(f"Direction: {direction.value}")
        
        # Confirmations needed
        confirmations.append("Price action confirms direction")
        confirmations.append("No immediate opposing pattern")
        confirmations.append("Within risk limits")
        
        return {'conditions': conditions, 'confirmations': confirmations}
    
    def _calculate_max_hold_time(self, current_time: datetime) -> int:
        """Calculate maximum hold time based on time of day"""
        from datetime import timezone
        
        # Convert pandas Timestamp to Python datetime if needed
        if hasattr(current_time, 'to_pydatetime'):
            current_time = current_time.to_pydatetime()
        
        # Ensure both times are timezone-naive for comparison
        if current_time.tzinfo is not None:
            current_time = current_time.replace(tzinfo=None)
        
        square_off = datetime.combine(current_time.date(), self.SQUARE_OFF_TIME)
        minutes_to_square_off = int((square_off - current_time).total_seconds() / 60)
        
        # Reduce by 5 minutes for safety
        return max(5, minutes_to_square_off - 5)
    
    def _minutes_to_market_close(self, current_time: datetime) -> float:
        """Calculate minutes until market close"""
        # Handle both timezone-aware and timezone-naive current_time
        if current_time.tzinfo is not None:
            close_time = datetime.combine(current_time.date(), self.MARKET_CLOSE, tzinfo=current_time.tzinfo)
        else:
            close_time = datetime.combine(current_time.date(), self.MARKET_CLOSE)
        delta = close_time - current_time
        return max(0, delta.total_seconds() / 60)
    
    def _calculate_trailing_stop(self, entry_plan: EntryPlan, current_price: float,
                                  high_since_entry: float, low_since_entry: float,
                                  is_long: bool) -> Optional[float]:
        """Calculate trailing stop level if activated"""
        
        # Check if trailing stop should be activated (at 1R profit)
        risk = abs(entry_plan.entry_price - entry_plan.stop_loss)
        profit = current_price - entry_plan.entry_price if is_long else entry_plan.entry_price - current_price
        
        if profit < risk:  # Not yet at 1R profit
            return None
        
        # Calculate trailing stop
        if is_long:
            # Trail below the lowest low since activation or use ATR
            trail_distance = max(
                entry_plan.trailing_stop_distance,
                (high_since_entry - current_price) * 0.3  # Trail 30% of retracement
            )
            return high_since_entry - trail_distance
        else:
            trail_distance = max(
                entry_plan.trailing_stop_distance,
                (current_price - low_since_entry) * 0.3
            )
            return low_since_entry + trail_distance
    
    def _is_opposing_pattern(self, pattern: PatternSignal, is_long: bool) -> bool:
        """Check if detected pattern opposes our position"""
        if is_long:
            return pattern.direction in [TrendDirection.BEARISH, TrendDirection.STRONG_BEARISH]
        else:
            return pattern.direction in [TrendDirection.BULLISH, TrendDirection.STRONG_BULLISH]
    
    def format_entry_alert(self, plan: EntryPlan) -> str:
        """Format entry plan for Telegram alert"""
        pattern_info = ""
        if plan.pattern_signal:
            pattern_info = f"""
🕯️ **Pattern:** {plan.pattern_signal.pattern.value.replace('_', ' ').title()}
📊 **Pattern Strength:** {plan.pattern_signal.strength_score}/100
🎯 **Context:** {plan.pattern_signal.context.get('trend', 'unknown')}
📈 **Volume Confirmed:** {'Yes' if plan.pattern_signal.context.get('volume_confirmed') else 'No'}
"""
        
        return f"""
🎯 **ENTRY SIGNAL - {plan.strategy.upper()}**

📋 **Trade Plan:**
• Symbol: {plan.symbol}
• Entry: ₹{plan.entry_price}
• Stop Loss: ₹{plan.stop_loss}
• Target: ₹{plan.target_price}
• Quantity: {plan.quantity}
• R:R: 1:{plan.risk_reward}

💰 **Risk Management:**
• Risk per Trade: ₹{plan.risk_per_trade:,.2f}
• Max Hold: {plan.max_hold_time_minutes} min
• Confidence: {plan.confidence:.0%}
{pattern_info}
✅ **Entry Conditions:**
{chr(10).join(['  • ' + c for c in plan.entry_conditions])}

⚠️ **Confirmations Required:**
{chr(10).join(['  • ' + c for c in plan.confirmation_required])}

⏰ Valid for {plan.validity_duration_minutes} minutes
"""
    
    def format_exit_alert(self, plan: ExitPlan, entry_plan: EntryPlan) -> str:
        """Format exit plan for Telegram alert"""
        
        status_emoji = "🟢" if plan.unrealized_pnl > 0 else "🔴" if plan.unrealized_pnl < 0 else "⚪"
        
        exit_info = ""
        if plan.should_exit:
            exit_info = f"""
🚨 **EXIT RECOMMENDATION: {plan.exit_reason.value.replace('_', ' ').upper()}**
💵 **Exit Price:** ₹{plan.exit_price}
⚡ **Exit Immediately:** {'Yes' if plan.exit_immediately else 'No'}
"""
        
        warning = ""
        if plan.time_exit_warning and not plan.should_exit:
            warning = f"""
⚠️ **TIME WARNING:** Market closes in {plan.time_to_close_minutes:.0f} minutes
"""
        
        opposing = ""
        if plan.opposing_pattern_detected:
            opposing = f"""
🔄 **Opposing Pattern:** {plan.opposing_pattern_detected.pattern.value}
"""
        
        return f"""
{status_emoji} **POSITION UPDATE - {entry_plan.symbol}**

📊 **Current Status:**
• Price: ₹{plan.current_price}
• P&L: ₹{plan.unrealized_pnl:,.2f} ({plan.pnl_percent:+.2f}%)
• R-Multiple: {plan.r_multiple_current:.2f}R

🎯 **Levels:**
• Stop: ₹{plan.stop_loss}
• Target: ₹{plan.target}
• Trailing: ₹{plan.trailing_stop if plan.trailing_stop else 'Not active'}

📈 **Risk/Reward:**
• Risk Remaining: {plan.risk_remaining:.2f}%
• Reward Remaining: {plan.reward_remaining:.2f}%
{exit_info}{warning}{opposing}
"""


# Convenience functions
def calculate_entry_levels(symbol: str, df: pd.DataFrame, 
                          capital: float = 100000,
                          pattern: Optional[PatternSignal] = None) -> Optional[EntryPlan]:
    """Quick entry calculation"""
    locator = EntryExitLocator()
    return locator.calculate_entry(symbol, df, pattern, capital=capital)


def calculate_exit_levels(trade_id: str, entry_plan: EntryPlan, 
                         current_price: float, df: pd.DataFrame,
                         entry_time: datetime, high: float, low: float) -> ExitPlan:
    """Quick exit calculation"""
    locator = EntryExitLocator()
    return locator.calculate_exit(trade_id, entry_plan, current_price, df,
                                  entry_time, high, low)


if __name__ == "__main__":
    # Test the entry/exit locator
    import yfinance as yf
    from candlestick_patterns import CandlestickPatternDetector
    
    print("🎯 Entry/Exit Locator - Test Mode")
    print("=" * 60)
    
    # Fetch data
    nifty = yf.Ticker("^NSEI")
    df = nifty.history(period="2d", interval="5m")
    
    # Detect patterns
    detector = CandlestickPatternDetector()
    pattern = detector.detect_latest(df)
    
    # Calculate entry
    locator = EntryExitLocator()
    entry = locator.calculate_entry("NIFTY", df, pattern, capital=100000)
    
    if entry:
        print("\n" + locator.format_entry_alert(entry))
        
        # Simulate exit calculation
        current_price = entry.target_price * 0.5  # Halfway to target
        exit_plan = locator.calculate_exit(
            "TEST-001", entry, current_price, df,
            pd.Timestamp.now(), entry.target_price, entry.stop_loss
        )
        print("\n" + locator.format_exit_alert(exit_plan, entry))
    else:
        print("\n❌ No valid entry calculated")
