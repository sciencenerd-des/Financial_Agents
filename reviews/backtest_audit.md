# Backtest Script Audit Report

**File Audited:** `~/Developer/Financial_Agents/scripts/backtest.py`  
**Reference:** `~/Developer/Financial_Agents/scripts/run_premarket_workflow.py`  
**Audit Date:** 2026-02-18  
**Auditor:** Code Reviewer Agent

---

## Executive Summary

The `backtest.py` script has **significant architectural differences** from `run_premarket_workflow.py` that would cause issues if integrated into the async workflow system. While it doesn't currently use yfinance, it lacks async patterns entirely, has no timeout handling, and has minimal error handling.

**Severity: MEDIUM-HIGH** - The script is functional in isolation but would block the event loop if called from async code.

---

## 1. Synchronous Code Blocking Async Event Loop

### Finding: ❌ CRITICAL (if integrated)

**Issue:** The entire `backtest.py` script is **synchronous** - it has no async/await patterns.

**Evidence:**
```python
# backtest.py - All methods are synchronous
def load_data(self, symbol: str, ...) -> pd.DataFrame:  # ← sync
def run_strategy(self, data: pd.DataFrame, ...):        # ← sync
def calculate_metrics(self, strategy_name: str):        # ← sync
def main():                                              # ← sync
```

**Comparison with run_premarket_workflow.py:**
```python
# run_premarket_workflow.py - Proper async patterns
async def fetch_yf_context() -> dict:                   # ← async
async def run(capital_inr: int = 2000):                 # ← async
async def first_populated_chain(...):                   # ← async
```

**Why This Matters:**
- If `backtest.py` is ever called from async code (like the orchestrator), it will **block the entire event loop**
- CPU-intensive backtesting calculations will freeze all other async operations
- No `asyncio.to_thread()` wrapping for CPU-bound work

**Recommendation:**
```python
# Wrap CPU-intensive backtesting in thread pool
async def run_backtest_async(...):
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        None, 
        self.run_strategy_sync, 
        data, strategy_fn, symbol
    )
```

---

## 2. Timeout Issues

### Finding: ❌ MISSING - No Timeout Protection

**Issue:** Zero timeout handling on any operation.

**Evidence - backtest.py:**
```python
# No timeouts anywhere in the codebase
data = engine.load_data(args.symbol, args.start, args.end)  # Could hang forever
result = engine.run_strategy(data, strategy_fn, args.symbol) # Unlimited execution time
```

**Comparison with run_premarket_workflow.py:**
```python
# Proper timeout wrapping throughout
groww_snap = await asyncio.wait_for(provider.snapshot(...), timeout=60)
yf_context = await asyncio.wait_for(fetch_yf_context(), timeout=60)
perception_result = await asyncio.wait_for(perception.evaluate(...), timeout=40)
draft = await asyncio.wait_for(drafting.plan(...), timeout=per_strategy_timeout)
```

**Risks:**
- Large date ranges could cause indefinite hangs
- Complex strategies with many signals could run forever
- No protection against runaway calculations

**Recommendation:**
```python
import asyncio
from functools import partial

async def run_with_timeout(self, data, strategy_fn, symbol, timeout=300):
    return await asyncio.wait_for(
        asyncio.to_thread(self.run_strategy, data, strategy_fn, symbol),
        timeout=timeout
    )
```

---

## 3. Error Handling Gaps

### Finding: ❌ SIGNIFICANT GAPS

**Issue:** Minimal error handling throughout the script.

| Location | Issue | Severity |
|----------|-------|----------|
| `load_data()` | No validation of date formats or range | MEDIUM |
| `run_strategy()` | No handling for empty DataFrames | HIGH |
| `run_strategy()` | `min(idx, len(data)-1)` could still index error | MEDIUM |
| `calculate_metrics()` | Division by zero not handled for `sharpe_ratio` | MEDIUM |
| `calculate_metrics()` | `np.std(returns)` could be zero | MEDIUM |
| `main()` | No try/except around file operations | HIGH |
| `main()` | `json.dump()` uses `default=str` but datetimes still problematic | LOW |

**Evidence - Fragile Code:**
```python
# No validation on inputs
data = engine.load_data(args.symbol, args.start, args.end)  # Could fail on bad dates

# No bounds checking
data_idx = data.index[min(idx, len(data)-1)]  # Assumes data has index

# Division by zero risk
sharpe = np.mean(returns) / np.std(returns) * np.sqrt(252)  # std could be 0

# No file I/O error handling
with open(output_path, 'w') as f:  # Could fail on permissions/disk space
    json.dump(asdict(result), f, indent=2, default=str)
```

**Comparison with run_premarket_workflow.py:**
```python
# Proper exception handling pattern
try:
    draft = await asyncio.wait_for(drafting.plan(...), timeout=per_strategy_timeout)
except Exception as exc:
    record.update({"status": "error", "error_type": type(exc).__name__, "error": str(exc)})
```

**Recommendation:**
```python
def calculate_metrics(self, strategy_name: str) -> BacktestResult:
    try:
        returns = np.diff(self.equity_curve) / self.equity_curve[:-1]
        std = np.std(returns)
        sharpe = (np.mean(returns) / std * np.sqrt(252)) if std > 0 else 0.0
    except Exception as e:
        logger.error(f"Metrics calculation failed: {e}")
        sharpe = 0.0
```

---

## 4. Comparison: What run_premarket_workflow.py Does Right

### ✅ Async-First Architecture
- All main functions are `async def`
- yfinance calls wrapped in `asyncio.to_thread()`
- Service calls properly awaited

### ✅ Defensive Timeouts
- Every external call has `asyncio.wait_for()` wrapper
- Configurable per-strategy timeout
- Prevents indefinite hangs

### ✅ Comprehensive Error Handling
- Try/except around each strategy execution
- Error metadata captured (type, message)
- Graceful degradation (failed strategies don't crash the run)

### ✅ Resource Management
- Cache clearing at start: `get_settings.cache_clear()`
- Proper client initialization patterns

---

## 5. What Was Missed in backtest.py

### Priority 1 - Critical

| Item | Why It Matters | Implementation |
|------|----------------|----------------|
| Async compatibility | Prevents blocking the orchestrator | Wrap in `asyncio.to_thread()` |
| Timeouts on calculations | Prevents runaway backtests | `asyncio.wait_for()` wrapper |
| Input validation | Prevents crashes on bad data | Validate dates, symbols |

### Priority 2 - Important

| Item | Why It Matters | Implementation |
|------|----------------|----------------|
| Structured logging | Debuggability | Use `logging` module |
| Result persistence error handling | Don't lose work on write failure | Try/except with retry |
| Empty data handling | Don't crash on missing data | Early returns with warnings |

### Priority 3 - Nice to Have

| Item | Why It Matters | Implementation |
|------|----------------|----------------|
| Progress reporting | Long-running backtests | Yield progress updates |
| Strategy validation | Fail fast on bad strategies | Schema validation |
| Configurable parameters | Flexibility | Pydantic settings like main app |

---

## 6. Specific Code Fixes Needed

### Fix 1: Add Async Wrapper
```python
# Add to BacktestEngine class
async def run_strategy_async(self, data: pd.DataFrame, strategy_fn: Callable, symbol: str) -> BacktestResult:
    """Async wrapper that runs sync code in thread pool"""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        None, 
        partial(self.run_strategy, data, strategy_fn, symbol)
    )
```

### Fix 2: Add Timeout Protection
```python
# In main() or calling code
result = await asyncio.wait_for(
    engine.run_strategy_async(data, strategy_fn, args.symbol),
    timeout=300  # 5 minute max
)
```

### Fix 3: Fix Division by Zero
```python
# In calculate_metrics()
returns = np.diff(self.equity_curve) / self.equity_curve[:-1]
std = np.std(returns)
sharpe = np.mean(returns) / std * np.sqrt(252) if std > 1e-10 and len(returns) > 1 else 0.0
```

### Fix 4: Add Input Validation
```python
def load_data(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
    try:
        start = pd.to_datetime(start_date)
        end = pd.to_datetime(end_date)
    except ValueError as e:
        raise ValueError(f"Invalid date format: {e}")
    
    if start >= end:
        raise ValueError("Start date must be before end date")
    
    if (end - start).days > 365 * 5:
        raise ValueError("Date range too large (max 5 years)")
    
    # ... rest of method
```

---

## 7. Architectural Recommendation

**Current State:** Standalone synchronous script  
**Desired State:** Async-compatible service that can be called from orchestrator

### Integration Pattern:
```python
# backtest_service.py
class BacktestService:
    async def run_backtest(self, request: BacktestRequest) -> BacktestResult:
        # Validate request
        # Run in thread pool with timeout
        # Return structured result with metadata
        pass
```

---

## Summary Table

| Check | Status | Notes |
|-------|--------|-------|
| Async compatibility | ❌ FAIL | Entirely synchronous, would block event loop |
| Timeout handling | ❌ FAIL | No timeouts anywhere |
| Error handling | ⚠️ PARTIAL | Basic handling, many gaps |
| Input validation | ❌ FAIL | No validation on dates, symbols |
| Resource cleanup | ✅ PASS | No external resources to clean up |
| Logging | ❌ FAIL | Uses print(), no structured logging |
| yfinance blocking | N/A | Doesn't use yfinance (but would block if added) |

**Overall Grade: D+**

The script works in isolation but is not production-ready for integration with the async workflow system.

---

## Action Items

1. **Immediate:** Add async wrapper and timeout protection
2. **Short-term:** Add comprehensive input validation
3. **Medium-term:** Implement structured logging
4. **Long-term:** Refactor as async-compatible service

---

*End of Audit Report*
