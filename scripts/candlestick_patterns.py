#!/usr/bin/env python3
"""
Candlestick Pattern Recognition System for Intraday Scalping
Detects classic candlestick patterns with strength scoring and context validation
"""

import numpy as np
import pandas as pd
from dataclasses import dataclass
from typing import Optional, List, Dict, Tuple
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class PatternType(Enum):
    """Candlestick pattern types"""
    DOJI = "doji"
    HAMMER = "hammer"
    SHOOTING_STAR = "shooting_star"
    BULLISH_ENGULFING = "bullish_engulfing"
    BEARISH_ENGULFING = "bearish_engulfing"
    MORNING_STAR = "morning_star"
    EVENING_STAR = "evening_star"
    BULLISH_HARAMI = "bullish_harami"
    BEARISH_HARAMI = "bearish_harami"
    BULLISH_MARUBOZU = "bullish_marubozu"
    BEARISH_MARUBOZU = "bearish_marubozu"
    SPINNING_TOP = "spinning_top"
    THREE_WHITE_SOLDIERS = "three_white_soldiers"
    THREE_BLACK_CROWS = "three_black_crows"
    PIERCING_LINE = "piercing_line"
    DARK_CLOUD_COVER = "dark_cloud_cover"


class TrendDirection(Enum):
    """Market trend direction"""
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"
    STRONG_BULLISH = "strong_bullish"
    STRONG_BEARISH = "strong_bearish"


@dataclass
class PatternSignal:
    """Candlestick pattern detection result"""
    pattern: PatternType
    direction: TrendDirection
    strength_score: int  # 0-100
    confidence: float  # 0.0-1.0
    entry_price: float
    stop_loss: float
    target_price: float
    risk_reward: float
    context: Dict
    timestamp: pd.Timestamp
    validity: str  # 'valid', 'weak', 'invalid'


class CandlestickPatternDetector:
    """
    Detects candlestick patterns with context-aware scoring
    Optimized for NIFTY/BANKNIFTY/FINNIFTY intraday scalping
    """
    
    def __init__(self, 
                 atr_period: int = 14,
                 volume_avg_period: int = 20,
                 trend_lookback: int = 10):
        self.atr_period = atr_period
        self.volume_avg_period = volume_avg_period
        self.trend_lookback = trend_lookback
        
        # Pattern-specific thresholds (tuned for Indian indices)
        self.thresholds = {
            'doji_body_ratio': 0.1,      # Body < 10% of range
            'hammer_shadow_ratio': 2.0,   # Lower shadow >= 2x body
            'engulfing_threshold': 1.2,   # Body engulfs previous by 20%
            'marubozu_wick_ratio': 0.05,  # Wicks < 5% of range
            'harami_threshold': 0.6,      # Body < 60% of previous body
            'volume_spike': 1.3,          # Volume > 130% of average
        }
    
    def detect_all_patterns(self, df: pd.DataFrame) -> List[PatternSignal]:
        """
        Detect all patterns in the dataframe and return valid signals
        
        Args:
            df: DataFrame with OHLCV columns (Open, High, Low, Close, Volume)
        
        Returns:
            List of PatternSignal objects sorted by strength
        """
        if len(df) < max(self.atr_period, self.trend_lookback, 5):
            return []
        
        signals = []
        
        # Single candle patterns
        for i in range(len(df)):
            if i >= self.atr_period:
                signal = self._detect_single_candle_patterns(df, i)
                if signal:
                    signals.append(signal)
        
        # Double candle patterns
        for i in range(1, len(df)):
            if i >= self.atr_period:
                signal = self._detect_double_candle_patterns(df, i)
                if signal:
                    signals.append(signal)
        
        # Triple candle patterns
        for i in range(2, len(df)):
            if i >= self.atr_period:
                signal = self._detect_triple_candle_patterns(df, i)
                if signal:
                    signals.append(signal)
        
        # Sort by strength score (descending)
        signals.sort(key=lambda x: x.strength_score, reverse=True)
        return signals
    
    def detect_latest(self, df: pd.DataFrame) -> Optional[PatternSignal]:
        """Detect pattern in the most recent candle only"""
        if len(df) < max(self.atr_period, 3):
            return None
        
        latest_idx = len(df) - 1
        
        # Try triple patterns first (highest confidence)
        if latest_idx >= 2:
            signal = self._detect_triple_candle_patterns(df, latest_idx)
            if signal and signal.strength_score >= 70:
                return signal
        
        # Then double patterns
        if latest_idx >= 1:
            signal = self._detect_double_candle_patterns(df, latest_idx)
            if signal and signal.strength_score >= 65:
                return signal
        
        # Finally single patterns
        signal = self._detect_single_candle_patterns(df, latest_idx)
        if signal and signal.strength_score >= 60:
            return signal
        
        return None
    
    def _detect_single_candle_patterns(self, df: pd.DataFrame, idx: int) -> Optional[PatternSignal]:
        """Detect single candle patterns (doji, hammer, marubozu, etc.)"""
        candle = df.iloc[idx]
        prev_candles = df.iloc[max(0, idx-self.trend_lookback):idx]
        
        body = abs(candle['Close'] - candle['Open'])
        range_candle = candle['High'] - candle['Low']
        upper_shadow = candle['High'] - max(candle['Open'], candle['Close'])
        lower_shadow = min(candle['Open'], candle['Close']) - candle['Low']
        
        if range_candle == 0:
            return None
        
        body_ratio = body / range_candle
        is_bullish = candle['Close'] > candle['Open']
        
        pattern = None
        direction = None
        base_strength = 50
        
        # Doji detection
        if body_ratio <= self.thresholds['doji_body_ratio']:
            pattern = PatternType.DOJI
            direction = TrendDirection.NEUTRAL
            base_strength = 60
            
        # Hammer detection (bullish reversal at bottom)
        elif (lower_shadow >= body * self.thresholds['hammer_shadow_ratio'] and
              upper_shadow <= body * 0.5 and
              not is_bullish):  # Small red or small green body
            pattern = PatternType.HAMMER
            direction = TrendDirection.BULLISH
            base_strength = 70
            
        # Shooting star detection (bearish reversal at top)
        elif (upper_shadow >= body * self.thresholds['hammer_shadow_ratio'] and
              lower_shadow <= body * 0.5 and
              is_bullish):  # Small green body
            pattern = PatternType.SHOOTING_STAR
            direction = TrendDirection.BEARISH
            base_strength = 70
            
        # Bullish Marubozu
        elif (is_bullish and 
              upper_shadow / range_candle <= self.thresholds['marubozu_wick_ratio'] and
              lower_shadow / range_candle <= self.thresholds['marubozu_wick_ratio'] and
              body_ratio > 0.9):
            pattern = PatternType.BULLISH_MARUBOZU
            direction = TrendDirection.STRONG_BULLISH
            base_strength = 75
            
        # Bearish Marubozu
        elif (not is_bullish and 
              upper_shadow / range_candle <= self.thresholds['marubozu_wick_ratio'] and
              lower_shadow / range_candle <= self.thresholds['marubozu_wick_ratio'] and
              body_ratio > 0.9):
            pattern = PatternType.BEARISH_MARUBOZU
            direction = TrendDirection.STRONG_BEARISH
            base_strength = 75
            
        # Spinning Top
        elif (body_ratio < 0.3 and 
              upper_shadow > body and 
              lower_shadow > body):
            pattern = PatternType.SPINNING_TOP
            direction = TrendDirection.NEUTRAL
            base_strength = 40  # Low conviction pattern
        
        if pattern is None:
            return None
        
        # Calculate context and final score
        context = self._calculate_context(df, idx, direction)
        strength_score = self._calculate_strength_score(
            pattern, direction, base_strength, context, df, idx
        )
        
        # Calculate entry/exit levels
        entry, stop, target, rr = self._calculate_levels(pattern, direction, df, idx)
        
        return PatternSignal(
            pattern=pattern,
            direction=direction,
            strength_score=strength_score,
            confidence=strength_score / 100.0,
            entry_price=entry,
            stop_loss=stop,
            target_price=target,
            risk_reward=rr,
            context=context,
            timestamp=df.index[idx],
            validity='valid' if strength_score >= 65 else 'weak' if strength_score >= 45 else 'invalid'
        )
    
    def _detect_double_candle_patterns(self, df: pd.DataFrame, idx: int) -> Optional[PatternSignal]:
        """Detect double candle patterns (engulfing, harami, etc.)"""
        if idx < 1:
            return None
            
        curr = df.iloc[idx]
        prev = df.iloc[idx - 1]
        
        curr_body = abs(curr['Close'] - curr['Open'])
        prev_body = abs(prev['Close'] - prev['Open'])
        
        if prev_body == 0:
            return None
        
        curr_is_bullish = curr['Close'] > curr['Open']
        prev_is_bullish = prev['Close'] > prev['Open']
        
        pattern = None
        direction = None
        base_strength = 60
        
        # Bullish Engulfing
        if (curr_is_bullish and not prev_is_bullish and
            curr['Open'] <= prev['Close'] and
            curr['Close'] >= prev['Open'] and
            curr_body >= prev_body * self.thresholds['engulfing_threshold']):
            pattern = PatternType.BULLISH_ENGULFING
            direction = TrendDirection.BULLISH
            base_strength = 75
            
        # Bearish Engulfing
        elif (not curr_is_bullish and prev_is_bullish and
              curr['Open'] >= prev['Close'] and
              curr['Close'] <= prev['Open'] and
              curr_body >= prev_body * self.thresholds['engulfing_threshold']):
            pattern = PatternType.BEARISH_ENGULFING
            direction = TrendDirection.BEARISH
            base_strength = 75
            
        # Bullish Harami
        elif (not curr_is_bullish and prev_is_bullish and
              curr['Open'] <= prev['Close'] and
              curr['Close'] >= prev['Open'] and
              curr_body <= prev_body * self.thresholds['harami_threshold']):
            pattern = PatternType.BULLISH_HARAMI
            direction = TrendDirection.BULLISH
            base_strength = 65
            
        # Bearish Harami
        elif (curr_is_bullish and not prev_is_bullish and
              curr['Open'] >= prev['Close'] and
              curr['Close'] <= prev['Open'] and
              curr_body <= prev_body * self.thresholds['harami_threshold']):
            pattern = PatternType.BEARISH_HARAMI
            direction = TrendDirection.BEARISH
            base_strength = 65
            
        # Piercing Line
        elif (curr_is_bullish and not prev_is_bullish and
              curr['Open'] < prev['Low'] and
              curr['Close'] > prev['Open'] + prev_body * 0.5):
            pattern = PatternType.PIERCING_LINE
            direction = TrendDirection.BULLISH
            base_strength = 70
            
        # Dark Cloud Cover
        elif (not curr_is_bullish and prev_is_bullish and
              curr['Open'] > prev['High'] and
              curr['Close'] < prev['Open'] + prev_body * 0.5):
            pattern = PatternType.DARK_CLOUD_COVER
            direction = TrendDirection.BEARISH
            base_strength = 70
        
        if pattern is None:
            return None
        
        # Calculate context and final score
        context = self._calculate_context(df, idx, direction)
        strength_score = self._calculate_strength_score(
            pattern, direction, base_strength, context, df, idx
        )
        
        # Calculate entry/exit levels
        entry, stop, target, rr = self._calculate_levels(pattern, direction, df, idx)
        
        return PatternSignal(
            pattern=pattern,
            direction=direction,
            strength_score=strength_score,
            confidence=strength_score / 100.0,
            entry_price=entry,
            stop_loss=stop,
            target_price=target,
            risk_reward=rr,
            context=context,
            timestamp=df.index[idx],
            validity='valid' if strength_score >= 65 else 'weak' if strength_score >= 45 else 'invalid'
        )
    
    def _detect_triple_candle_patterns(self, df: pd.DataFrame, idx: int) -> Optional[PatternSignal]:
        """Detect triple candle patterns (morning/evening star, 3 soldiers/crows)"""
        if idx < 2:
            return None
            
        c1 = df.iloc[idx - 2]  # First candle
        c2 = df.iloc[idx - 1]  # Middle candle (star)
        c3 = df.iloc[idx]       # Confirmation candle
        
        c1_body = abs(c1['Close'] - c1['Open'])
        c2_body = abs(c2['Close'] - c2['Open'])
        c3_body = abs(c3['Close'] - c3['Open'])
        c1_range = c1['High'] - c1['Low']
        c2_range = c2['High'] - c2['Low']
        
        if c1_body == 0 or c1_range == 0:
            return None
        
        c1_bullish = c1['Close'] > c1['Open']
        c2_bullish = c2['Close'] > c2['Open']
        c3_bullish = c3['Close'] > c3['Open']
        
        pattern = None
        direction = None
        base_strength = 70
        
        # Morning Star (bullish reversal)
        if (not c1_bullish and  # First is bearish
            c2_body <= c1_body * 0.3 and  # Small body star
            c2['High'] < c1['Open'] and  # Gap down
            c3_bullish and  # Third is bullish
            c3['Close'] > c1['Open'] + c1_body * 0.5):  # Strong close
            pattern = PatternType.MORNING_STAR
            direction = TrendDirection.BULLISH
            base_strength = 80
            
        # Evening Star (bearish reversal)
        elif (c1_bullish and  # First is bullish
              c2_body <= c1_body * 0.3 and  # Small body star
              c2['Low'] > c1['Close'] and  # Gap up
              not c3_bullish and  # Third is bearish
              c3['Close'] < c1['Open'] + c1_body * 0.5):  # Strong close down
            pattern = PatternType.EVENING_STAR
            direction = TrendDirection.BEARISH
            base_strength = 80
            
        # Three White Soldiers
        elif (c1_bullish and c2_bullish and c3_bullish and
              c3['Close'] > c2['Close'] > c1['Close'] and
              c3['Open'] > c2['Open'] > c1['Open'] and
              c2['Open'] >= c1['Close'] * 0.99 and  # Near previous close
              c3['Open'] >= c2['Close'] * 0.99):
            pattern = PatternType.THREE_WHITE_SOLDIERS
            direction = TrendDirection.STRONG_BULLISH
            base_strength = 85
            
        # Three Black Crows
        elif (not c1_bullish and not c2_bullish and not c3_bullish and
              c3['Close'] < c2['Close'] < c1['Close'] and
              c3['Open'] < c2['Open'] < c1['Open'] and
              c2['Open'] <= c1['Close'] * 1.01 and
              c3['Open'] <= c2['Close'] * 1.01):
            pattern = PatternType.THREE_BLACK_CROWS
            direction = TrendDirection.STRONG_BEARISH
            base_strength = 85
        
        if pattern is None:
            return None
        
        # Calculate context and final score
        context = self._calculate_context(df, idx, direction)
        strength_score = self._calculate_strength_score(
            pattern, direction, base_strength, context, df, idx
        )
        
        # Calculate entry/exit levels
        entry, stop, target, rr = self._calculate_levels(pattern, direction, df, idx)
        
        return PatternSignal(
            pattern=pattern,
            direction=direction,
            strength_score=strength_score,
            confidence=strength_score / 100.0,
            entry_price=entry,
            stop_loss=stop,
            target_price=target,
            risk_reward=rr,
            context=context,
            timestamp=df.index[idx],
            validity='valid' if strength_score >= 65 else 'weak' if strength_score >= 45 else 'invalid'
        )
    
    def _calculate_context(self, df: pd.DataFrame, idx: int, direction: TrendDirection) -> Dict:
        """Calculate market context for pattern validation"""
        context = {}
        
        # Trend analysis
        lookback = min(idx, self.trend_lookback)
        if lookback > 0:
            past_closes = df.iloc[idx-lookback:idx]['Close'].values
            if len(past_closes) >= 3:
                # Simple trend detection using linear regression slope
                x = np.arange(len(past_closes))
                slope = np.polyfit(x, past_closes, 1)[0]
                avg_price = np.mean(past_closes)
                trend_pct = (slope * len(past_closes)) / avg_price * 100
                context['trend_slope'] = slope
                context['trend_pct'] = trend_pct
                
                if trend_pct > 1.5:
                    context['trend'] = 'strong_uptrend'
                elif trend_pct > 0.5:
                    context['trend'] = 'uptrend'
                elif trend_pct < -1.5:
                    context['trend'] = 'strong_downtrend'
                elif trend_pct < -0.5:
                    context['trend'] = 'downtrend'
                else:
                    context['trend'] = 'sideways'
            else:
                context['trend'] = 'unknown'
        
        # Volume analysis
        if 'Volume' in df.columns and idx >= self.volume_avg_period:
            avg_volume = df.iloc[idx-self.volume_avg_period:idx]['Volume'].mean()
            current_volume = df.iloc[idx]['Volume']
            volume_ratio = current_volume / avg_volume if avg_volume > 0 else 1.0
            context['volume_ratio'] = volume_ratio
            context['volume_confirmed'] = volume_ratio >= self.thresholds['volume_spike']
        else:
            context['volume_ratio'] = 1.0
            context['volume_confirmed'] = False
        
        # Support/Resistance levels
        if idx >= 10:
            recent = df.iloc[idx-10:idx+1]
            context['support'] = recent['Low'].min()
            context['resistance'] = recent['High'].max()
            current_price = df.iloc[idx]['Close']
            context['near_support'] = current_price <= context['support'] * 1.005
            context['near_resistance'] = current_price >= context['resistance'] * 0.995
        
        # ATR for volatility
        if idx >= self.atr_period:
            atr = self._calculate_atr(df.iloc[idx-self.atr_period:idx+1])
            context['atr'] = atr
            context['atr_pct'] = atr / df.iloc[idx]['Close'] * 100
        else:
            context['atr'] = df.iloc[idx]['High'] - df.iloc[idx]['Low']
            context['atr_pct'] = context['atr'] / df.iloc[idx]['Close'] * 100
        
        return context
    
    def _calculate_strength_score(self, pattern: PatternType, direction: TrendDirection,
                                   base_score: int, context: Dict, df: pd.DataFrame, 
                                   idx: int) -> int:
        """Calculate final strength score with context adjustments"""
        score = base_score
        
        # Trend alignment bonus (pattern against trend = better reversal signal)
        trend = context.get('trend', 'unknown')
        if direction in [TrendDirection.BULLISH, TrendDirection.STRONG_BULLISH]:
            if trend in ['strong_downtrend', 'downtrend']:
                score += 10  # Reversal at bottom
            elif trend in ['strong_uptrend']:
                score -= 5   # Continuation in strong trend (less edge)
        elif direction in [TrendDirection.BEARISH, TrendDirection.STRONG_BEARISH]:
            if trend in ['strong_uptrend', 'uptrend']:
                score += 10  # Reversal at top
            elif trend in ['strong_downtrend']:
                score -= 5   # Continuation in strong trend
        
        # Volume confirmation bonus
        if context.get('volume_confirmed', False):
            score += 10
        
        # Support/Resistance alignment
        if direction in [TrendDirection.BULLISH, TrendDirection.STRONG_BULLISH]:
            if context.get('near_support', False):
                score += 8  # Bounce from support
        elif direction in [TrendDirection.BEARISH, TrendDirection.STRONG_BEARISH]:
            if context.get('near_resistance', False):
                score += 8  # Rejection at resistance
        
        # Pattern-specific adjustments
        if pattern in [PatternType.MORNING_STAR, PatternType.EVENING_STAR,
                       PatternType.THREE_WHITE_SOLDIERS, PatternType.THREE_BLACK_CROWS]:
            score += 5  # Triple patterns have higher reliability
        
        # Cap at 100
        return min(100, max(0, score))
    
    def _calculate_levels(self, pattern: PatternType, direction: TrendDirection,
                          df: pd.DataFrame, idx: int) -> Tuple[float, float, float, float]:
        """Calculate entry, stop-loss, target, and R:R levels"""
        candle = df.iloc[idx]
        atr = self._calculate_atr(df.iloc[max(0, idx-self.atr_period):idx+1]) if idx >= self.atr_period else candle['High'] - candle['Low']
        
        entry = candle['Close']
        
        if direction in [TrendDirection.BULLISH, TrendDirection.STRONG_BULLISH]:
            # For bullish patterns
            if pattern == PatternType.HAMMER:
                stop = candle['Low'] - atr * 0.2
            elif pattern == PatternType.MORNING_STAR:
                stop = min(df.iloc[idx-2]['Low'], candle['Low']) - atr * 0.1
            else:
                stop = candle['Low'] - atr * 0.3
            
            risk = entry - stop
            target = entry + risk * 1.85  # Minimum 1:1.85 R:R
            
        else:
            # For bearish patterns
            if pattern == PatternType.SHOOTING_STAR:
                stop = candle['High'] + atr * 0.2
            elif pattern == PatternType.EVENING_STAR:
                stop = max(df.iloc[idx-2]['High'], candle['High']) + atr * 0.1
            else:
                stop = candle['High'] + atr * 0.3
            
            risk = stop - entry
            target = entry - risk * 1.85
        
        rr = 1.85 if risk > 0 else 0
        
        return round(entry, 2), round(stop, 2), round(target, 2), round(rr, 2)
    
    def _calculate_atr(self, df: pd.DataFrame) -> float:
        """Calculate Average True Range"""
        if len(df) < 2:
            return df['High'].iloc[-1] - df['Low'].iloc[-1] if len(df) > 0 else 0
        
        highs = df['High'].values
        lows = df['Low'].values
        closes = df['Close'].values
        
        tr1 = highs[1:] - lows[1:]
        tr2 = np.abs(highs[1:] - closes[:-1])
        tr3 = np.abs(lows[1:] - closes[:-1])
        
        tr = np.maximum(np.maximum(tr1, tr2), tr3)
        return float(np.mean(tr))
    
    def get_pattern_description(self, pattern: PatternType) -> str:
        """Get human-readable description of pattern"""
        descriptions = {
            PatternType.DOJI: "⚖️ Doji - Indecision candle, potential reversal",
            PatternType.HAMMER: "🔨 Hammer - Bullish reversal at support",
            PatternType.SHOOTING_STAR: "⭐ Shooting Star - Bearish reversal at resistance",
            PatternType.BULLISH_ENGULFING: "🟢 Bullish Engulfing - Strong bullish reversal",
            PatternType.BEARISH_ENGULFING: "🔴 Bearish Engulfing - Strong bearish reversal",
            PatternType.MORNING_STAR: "🌅 Morning Star - Three-candle bullish reversal",
            PatternType.EVENING_STAR: "🌆 Evening Star - Three-candle bearish reversal",
            PatternType.BULLISH_HARAMI: "🟡 Bullish Harami - Potential bullish reversal",
            PatternType.BEARISH_HARAMI: "🟠 Bearish Harami - Potential bearish reversal",
            PatternType.BULLISH_MARUBOZU: "💚 Bullish Marubozu - Strong buying pressure",
            PatternType.BEARISH_MARUBOZU: "❤️ Bearish Marubozu - Strong selling pressure",
            PatternType.SPINNING_TOP: "🔄 Spinning Top - Market indecision",
            PatternType.THREE_WHITE_SOLDIERS: "🎖️ Three White Soldiers - Strong uptrend",
            PatternType.THREE_BLACK_CROWS: "🐦‍⬛ Three Black Crows - Strong downtrend",
            PatternType.PIERCING_LINE: "⚡ Piercing Line - Bullish reversal",
            PatternType.DARK_CLOUD_COVER: "🌩️ Dark Cloud Cover - Bearish reversal",
        }
        return descriptions.get(pattern, "Unknown pattern")


# Convenience function for quick pattern detection
def detect_patterns(df: pd.DataFrame, min_strength: int = 60) -> List[PatternSignal]:
    """
    Quick pattern detection with filtering
    
    Args:
        df: OHLCV DataFrame
        min_strength: Minimum strength score to include (0-100)
    
    Returns:
        List of PatternSignal objects with strength >= min_strength
    """
    detector = CandlestickPatternDetector()
    signals = detector.detect_all_patterns(df)
    return [s for s in signals if s.strength_score >= min_strength]


def detect_latest_pattern(df: pd.DataFrame) -> Optional[PatternSignal]:
    """
    Detect pattern in latest candle only
    
    Args:
        df: OHLCV DataFrame
    
    Returns:
        PatternSignal if pattern detected, None otherwise
    """
    detector = CandlestickPatternDetector()
    return detector.detect_latest(df)


if __name__ == "__main__":
    # Test the pattern detector
    import yfinance as yf
    
    print("🕯️ Candlestick Pattern Detector - Test Mode")
    print("=" * 60)
    
    # Fetch NIFTY data
    nifty = yf.Ticker("^NSEI")
    df = nifty.history(period="5d", interval="15m")
    
    detector = CandlestickPatternDetector()
    signals = detector.detect_all_patterns(df)
    
    print(f"\n📊 Detected {len(signals)} patterns in latest NIFTY data")
    print("-" * 60)
    
    for signal in signals[:5]:  # Show top 5
        print(f"\n{detector.get_pattern_description(signal.pattern)}")
        print(f"   Direction: {signal.direction.value}")
        print(f"   Strength: {signal.strength_score}/100")
        print(f"   Confidence: {signal.confidence:.0%}")
        print(f"   Entry: ₹{signal.entry_price}")
        print(f"   Stop: ₹{signal.stop_loss}")
        print(f"   Target: ₹{signal.target_price}")
        print(f"   R:R: 1:{signal.risk_reward}")
        print(f"   Trend: {signal.context.get('trend', 'unknown')}")
        print(f"   Volume Confirm: {signal.context.get('volume_confirmed', False)}")
