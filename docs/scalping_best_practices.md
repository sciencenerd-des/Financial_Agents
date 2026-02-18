# Intraday Scalping Best Practices — Indian Markets (NIFTY/BANKNIFTY)

## Core Principles of Professional Scalpers

### 1. Risk Management (Non-Negotiable)

| Rule | Your Setting | Professional Standard |
|------|--------------|----------------------|
| **Max Loss Per Trade** | ₹500 (1% of ₹50K) | 0.5-1% of capital |
| **Max Daily Loss** | ₹2,000 (4% of capital) | 3-5% daily stop |
| **Risk:Reward Ratio** | **1.85** (updated) | 1:1.5 to 1:2 minimum |
| **Position Sizing** | Fixed lots (50 qty) | 1-2% risk per trade |

### 2. Time Windows (Critical for Scalping)

```
Market Hours: 9:15 AM - 3:30 PM IST

⛔ AVOID (9:15 - 9:25 AM)
   - High volatility, wide spreads
   - Institutional order flow
   - False breakouts common
   → Use for observation only

✅ PRIME WINDOW 1 (9:25 AM - 11:30 AM)
   - Best liquidity
   - Clear trends establish
   - Tight spreads
   → Primary trading window

⚠️ CAUTION (11:30 AM - 1:30 PM)
   - Low volume chop
   - Whipsaws common
   → Reduce size, wider stops

✅ PRIME WINDOW 2 (2:00 PM - 3:15 PM)
   - Momentum builds
   - Institutional repositioning
   → Secondary trading window

⛔ MANDATORY EXIT (3:15 - 3:30 PM)
   - Close ALL positions
   - No overnight carry
   → Risk of gap-up/down
```

### 3. Entry Rules (Strict Discipline)

**Valid Entry Conditions (ALL must be true):**

1. **Price Action**
   - Price at key level (VWAP, ORB, PDH/PDL)
   - 3+ candles in direction of trade
   - Volume > 20-period average

2. **Spread Check**
   - Bid-ask spread < 0.05% of premium
   - Minimum 100 lots on bid/ask

3. **Volatility Check**
   - IV Rank 30-70 (not extreme)
   - VIX stable (< 2% change from open)

4. **Position Sizing Formula**
   ```
   Risk Amount = Capital × Risk%
   Stop Loss Points = Entry - Stop Price
   Quantity = Risk Amount / Stop Loss Points
   
   Example:
   - Capital: ₹50,000
   - Risk: 1% = ₹500
   - Entry: 200, Stop: 195 (5 points)
   - Quantity = 500 / 5 = 100 units
   ```

### 4. Exit Rules (Equally Important)

**Hard Stops (Mechanical):**
- Stop loss hit → Exit immediately (no hesitation)
- Time stop: Exit if no move in 15 minutes
- Trailing stop: Lock profits at 1R, move to breakeven at 1.5R

**Profit Taking:**
- Target 1: 50% position at 1R
- Target 2: 25% at 1.5R
- Target 3: 25% at 2R (runner)

**End of Day Rule:**
- ALL positions closed by 3:15 PM
- No exceptions
- Mark P&L, review, reset

### 5. Pre-Market Routine (9:00 - 9:15 AM)

**Checklist:**
- [ ] Overnight global markets (US, Asia)
- [ ] SGX Nifty trend
- [ ] Economic calendar (no major events?)
- [ ] Previous day high/low levels marked
- [ ] VWAP calculated from pre-market
- [ ] Opening range defined (first 5 min)

**Mental Preparation:**
- [ ] Daily loss limit set (₹2,000)
- [ ] Max trades set (5-7 per day)
- [ ] Distractions eliminated
- [ ] Trading journal ready

### 6. Post-Market Review (3:30 - 4:00 PM)

**Required Analysis:**
1. Total trades taken
2. Win rate (target: > 50%)
3. Average winner vs average loser
4. Biggest mistake
5. What worked / didn't work

**Weekly Review:**
- Equity curve analysis
- Drawdown periods identified
- Strategy performance by day/time
- Psychological state correlation

### 7. Scalping-Specific Strategies

**Strategy A: VWAP Bounce**
- Entry: Price touches VWAP + rejection candle
- Stop: Below VWAP (0.3% for NIFTY)
- Target: Next resistance/support (1:1.85 R:R)
- Best time: 10:00 AM - 11:30 AM

**Strategy B: Opening Range Breakout**
- Entry: Break of first 15-min range
- Stop: Other side of range
- Target: 1.5x range width
- Best time: 9:30 AM - 10:30 AM

**Strategy C: Order Flow Scalping**
- Entry: Large limit orders absorbed
- Stop: 5-10 points against
- Target: Next liquidity pool
- Best time: High volume periods

### 8. Technology Requirements

**Latency:**
- Order placement < 100ms
- Market data latency < 50ms
- Co-location not needed for retail

**Monitoring:**
- Real-time P&L tracker
- Position heat map
- Greeks monitor (for options)
- Auto stop-loss (mandatory)

### 9. Psychology Rules

**Emotional Control:**
- Never revenge trade
- No FOMO entries
- Skip if not 100% focused
- Walk away after 2 consecutive losses

**Journaling:**
- Screenshot every entry/exit
- Note emotional state
- Rate trade quality 1-10
- Weekly pattern review

### 10. Monthly Performance Targets

| Metric | Target | Action if Missed |
|--------|--------|------------------|
| Win Rate | > 50% | Review entry criteria |
| Profit Factor | > 1.5 | Cut losers faster |
| Max Drawdown | < 10% | Reduce position size |
| Breakeven Days | < 30% | Improve setup quality |

## Implementation Checklist

- [ ] Update auto-approval R:R to 1.85 ✓
- [ ] Add time-window filtering to pre-market workflow
- [ ] Implement spread check before execution
- [ ] Add position sizing calculator
- [ ] Create real-time P&L dashboard
- [ ] Set up end-of-day auto-close
- [ ] Build trade journaling system

---
*Reference: Adapted from professional prop firm scalping playbooks*
