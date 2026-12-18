# Options Trading Agent — Research Report

**Project:** NSE F&O Five-Agent Mesh Trading System
**Date:** February 2026
**Scope:** Deep static analysis of all source files — no code was modified
**Focus:** Root-cause diagnosis of misbehavior; ratings for Reliability, Security, and Trading Logic

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [System Architecture Overview](#2-system-architecture-overview)
3. [Critical Bugs — Why the Agent Misbehaves](#3-critical-bugs--why-the-agent-misbehaves)
4. [Trading Logic Analysis](#4-trading-logic-analysis)
5. [Reliability Analysis](#5-reliability-analysis)
6. [Security Analysis](#6-security-analysis)
7. [Architecture vs. Implementation Gap](#7-architecture-vs-implementation-gap)
8. [Ratings Summary](#8-ratings-summary)
9. [Priority Fix List](#9-priority-fix-list)

---

## 1. Executive Summary

The trading agent is a five-node pipeline (Perception → Drafting → Verification → Orchestrator → Translation) wrapped in a FastAPI gateway and orchestrated by a premarket runner script. The system has been built with genuine architectural ambition, and several components — API key authentication, structured audit logging, SQL injection prevention, and the market time-window logic — are implemented correctly.

However, **the system cannot currently execute any auto-approved trades**, and several secondary flaws would prevent reliable operation even if the primary bug were fixed. The three headline findings are:

- **CRITICAL (P0):** The auto-approval engine sends a completely wrong HTTP payload to the orchestrator. The orchestrator requires `{approve: bool, approval_token: str}` but the auto-approver sends `{approved_by, reason, mode, pattern_data}`. Because the orchestrator explicitly validates the approval token via UUID match, every auto-approval attempt is rejected with HTTP 400 or 422. This is the single reason no trades are being executed.

- **CRITICAL (P1):** Even if the approval bug were fixed, trade legs contain `strike=0` (a hardcoded placeholder in the fallback plan generator), and actual market prices fall back to hardcoded constants (`NIFTY: 22450.0`, `BANKNIFTY: 47800.0`). Any trade that executes would do so at stale fictional prices with undefined strikes.

- **SIGNIFICANT (P2):** The LLM drafting call is capped at `max_tokens=260`. A complete trade plan JSON (strategy, rationale, legs with strikes, expiries, Greeks) requires at minimum 400–600 tokens. The output will be truncated nearly every time, causing the validation + repair loop to fire and ultimately fall back to the hardcoded plan with `strike=0`.

**Aggregate ratings:**

| Dimension | Score | Grade |
|---|---|---|
| Reliability | 3 / 10 | F |
| Security | 6 / 10 | C |
| Trading Logic | 3 / 10 | F |

---

## 2. System Architecture Overview

The intended design is a five-agent HTTP mesh coordinated by a FastAPI gateway:

```
Market Data (yfinance / Groww)
        │
        ▼
  [Perception Agent]  ──→  regime + IV surface + flow signals
        │
        ▼
  [Drafting Agent]    ──→  LLM-generated trade plan with legs, strikes, Greeks
        │
        ▼
  [Verification Agent] ──→  risk checks, score, PASS/FAIL
        │
        ▼
  [Orchestrator]      ──→  approval gate (human or auto), portfolio delta check
        │
        ▼
  [Translation Agent] ──→  regulatory formatting, execution routing
        │
        ▼
  execute_approved_trades.py  ──→  paper trade execution + Telegram notification
```

The gateway enforces API key authentication on all routes. A separate `paper_trading_auto_approve.py` script is intended to automatically approve trades that meet quality thresholds (confidence ≥ 90%, R:R ≥ 1.85), removing the human-in-the-loop step for paper trading.

The `run_premarket_workflow.py` script orchestrates the full daily cycle and drives all agents in sequence before market open.

---

## 3. Critical Bugs — Why the Agent Misbehaves

### BUG-01 (P0) — Auto-Approval Contract Mismatch: The Core Cause of Failure

**Files:** `scripts/paper_trading_auto_approve.py`, `agents/orchestrator/service.py`, `shared/contracts.py`

This is the definitive root cause of the agent failing to behave as intended.

**What the orchestrator expects:**

`shared/contracts.py` defines `WorkflowApproveRequest`:
```python
class WorkflowApproveRequest(BaseModel):
    approve: bool
    approval_token: str          # UUID generated when workflow was created
    reason: Optional[str] = None
```

`agents/orchestrator/service.py` enforces this explicitly:
```python
# Line 123
if workflow.approval_token != request.approval_token:
    raise WorkflowApprovalError("approval token mismatch")
```

**What the auto-approver actually sends:**

`paper_trading_auto_approve.py` constructs and POSTs this payload instead:
```python
{
    'approved_by': 'paper_trading_engine',
    'reason': '...',
    'mode': 'paper_trading',
    'pattern_data': {...}
}
```

The fields `approve` (bool) and `approval_token` (UUID string) are entirely absent. The gateway will return HTTP 422 Unprocessable Entity before the orchestrator even sees the request. The orchestrator never marks the workflow as `APPROVED`. The executor script polls for `status=approved` and finds nothing. No trades execute.

Additionally, the auto-approver never reads the `approval_token` from the workflow record. Even if the payload fields were corrected, the token would be missing because the code never fetches it from the orchestrator's `GET /v1/workflows/{id}` endpoint before calling the approval endpoint.

**Impact:** 100% of auto-approval attempts fail silently. The system appears to run without error but produces no executed trades.

---

### BUG-02 (P1) — Trade Legs Contain `strike=0`

**File:** `agents/drafting/service.py`, `_fallback_plan()` method

When the LLM output fails validation (which happens frequently — see BUG-03 below), the drafting service falls back to a hardcoded plan. That plan constructs both legs as:

```python
TradeLeg(
    action="sell",
    instrument="NIFTY",
    strike=0,          # ← placeholder, not a real strike
    expiry="...",
    quantity=50,
    delta=-0.3
)
```

A strike of `0` is not a valid NSE options contract. Any downstream system that tries to look up this contract (for pricing, margin, or execution) will either error or silently use a wrong instrument. The verification agent does not check for `strike == 0`.

---

### BUG-03 (P1) — LLM Token Budget Too Low for Trade Plan JSON

**File:** `agents/drafting/service.py`

```python
response = await client.messages.create(
    model=...,
    max_tokens=260,    # ← far too low
    ...
)
```

A minimal valid trade plan JSON (strategy name, 2 legs with strike/expiry/delta/quantity, entry conditions, exit conditions, rationale, confidence) requires approximately 400–700 tokens. At 260 tokens the output is truncated mid-stream, producing malformed JSON. The drafting service catches the `ValidationError`, attempts one repair call (also with inadequate budget), then falls back to `_fallback_plan()` with `strike=0`.

The live_referee workflow in `process_workflows.py` has the same problem with `max_tokens=420` for decisions that include structured JSON with reasoning.

**Impact:** The fallback path is the *normal* path, not the exception path. The agent almost never produces a real LLM-generated trade plan.

---

### BUG-04 (P1) — Hardcoded Fallback Market Prices

**File:** `scripts/execute_approved_trades.py`

```python
FALLBACK_PRICES = {
    'NIFTY': 22450.0,
    'BANKNIFTY': 47800.0,
    'FINNIFTY': 12300.0
}
```

These constants are used when both Groww and yfinance price fetches fail. NIFTY currently trades around 22,000–24,500 depending on the day; using a stale constant means entry prices recorded in the paper trade database may be materially incorrect. P&L calculations derived from these prices are unreliable.

---

### BUG-05 (P2) — Portfolio State Hardcoded to Zeros

**File:** `scripts/run_premarket_workflow.py`

```python
portfolio_state = PortfolioStatePayload(
    net_delta=0.0,
    net_vega_pct=0.01,
    margin_utilization=0.10,
    daily_pnl_pct=0.0
)
```

This value is sent to every orchestrator risk check on every run, regardless of what trades were placed in prior sessions. The orchestrator's delta/margin/vega guardrails operate on this fictional zero-state, meaning risk limits are never actually enforced against real accumulated positions.

---

### BUG-06 (P2) — `max_pain` Type Violation in Perception Request

**File:** `scripts/run_premarket_workflow.py`

```python
features={
    'realized_vol': ...,
    'iv_percentile': ...,
    'pcr': ...,
    'trend_strength': ...,
    'max_pain': max_pain_level,   # can be None
}
```

`PerceptionEvaluateRequest.features` is typed as `dict[str, float]`. When `max_pain_level` is `None` (which happens when the Groww fetch fails), Pydantic will raise a `ValidationError` on the entire request. The perception call fails and the premarket workflow either errors or proceeds with no regime signal.

---

### BUG-07 (P2) — InMemoryWorkflowRepository: No Cross-Run Persistence

**File:** `scripts/run_premarket_workflow.py`

```python
workflow_repo = InMemoryWorkflowRepository()
event_bus = InMemoryBus()
```

Every time `run_premarket_workflow.py` executes, it starts with a clean in-memory state. Any workflows created in the previous run are lost. If a trade was in `PENDING_APPROVAL` state when the script terminated, it cannot be retrieved or approved in a subsequent run. This is why the system architecture document specifies Redis/PostgreSQL-backed repositories — the in-memory implementation was intended only for testing.

---

### BUG-08 (P3) — Hardcoded PCR Fallback

**File:** `scripts/run_premarket_workflow.py`

```python
if pcr is None:
    pcr = 1.08 if nifty_gap_pct < 0 else 0.95
```

The Put/Call Ratio is a significant market sentiment indicator. Hardcoding it based only on the overnight gap direction collapses days with different real PCR values into one of two fixed values (1.08 or 0.95). This distorts the regime classification signal for every session where the Groww PCR fetch fails.

---

### BUG-09 (P3) — Dead Code: `LAST_HOUR` Phase

**File:** `shared/time_windows.py`

`MarketPhase.LAST_HOUR` is defined in the enum but is never returned by `get_market_phase()`. The function goes directly from `PRIME_AFTERNOON` to `POST_MARKET`. Any caller expecting a `LAST_HOUR` phase (e.g., for tightening stops in the final 30 minutes) will never receive it.

---

### BUG-10 (P3) — Missing `Optional` Import in `market_symbols.py`

**File:** `shared/market_symbols.py`

`get_symbol_info()` declares its return type as `Optional[SymbolConfig]` but `Optional` is not imported from `typing`. This will raise a `NameError` at module load time in Python 3.9 and below (it works in 3.10+ only because `Optional` can be expressed as `X | None`). Any import of this module on an older runtime crashes the entire process.

---

## 4. Trading Logic Analysis

### 4.1 Regime Classification (Perception Agent)

**Implemented:** Simple rule-based classification using 4 features (`realized_vol`, `iv_percentile`, `pcr`, `trend_strength`) and fixed thresholds.

**Architecture promised:** HMM (Hidden Markov Model) with 6 states, continuous probability updates, SABR-calibrated IV surface.

**Gap analysis:**

The rule-based classifier produces 4 regimes: `high_vol_breakout`, `low_vol_range`, `directional_trend`, `transition`. The system architecture specifies 6 HMM-classified regimes. More importantly, HMM is a sequential model — it incorporates the previous regime state into the classification. The current implementation has no memory between calls; each call re-classifies from scratch using threshold comparisons.

Confidence is computed as:
```
confidence = min(0.95, max(0.45, 0.55 + |ivp - 0.5| × 0.4 + |trend - 0.5| × 0.3))
```

This is a deterministic arithmetic formula. The agent will report `confidence=0.95` any time IV and trend are extreme, even if those extremes conflict with each other. There is no probabilistic model behind the number.

The `analyze_global_context()` method (which uses US/European market data) exists in the perception service but is never called from the main `evaluate()` path. Global context is fetched by the premarket runner but only for display; it does not influence regime detection.

**Rating: 3/10** — Functional for basic classification, no predictive power, architecture promises unfulfilled.

---

### 4.2 Trade Plan Generation (Drafting Agent)

**Implemented:** LLM call with 260-token budget, fallback to hardcoded plan with `strike=0` and quantity=50.

**Architecture promised:** LLM-driven strategy selection conditioned on regime signal, risk budget, and current portfolio Greeks; real strike selection based on IV surface; Kelly-fraction position sizing.

**Gap analysis:**

The critical issues are:

**Strike resolution:** Strikes are never resolved to real NSE contract prices. The LLM is asked to produce a strike value in JSON, but the schema only captures `{'strategy', 'entry_conditions', 'exit_conditions', 'rationale', 'confidence'}`. Actual legs (with real strike prices) are not in the LLM output schema (`_DRAFT_RESPONSE_SCHEMA`). They come only from the fallback plan, where they are `0`.

**Fixed R:R:** Both `expected_return` and `max_loss` in every trade plan are computed as fixed multiples of `risk_budget`:
```python
expected_return = risk_budget * 1.6
max_loss = risk_budget * 0.95
```
This gives a constant R:R of approximately 1.68:1 regardless of market conditions, IV, or strategy type. A straddle in a low-vol environment should have a very different R:R than a directional spread in a trending market.

**Kelly criterion:** The architecture specifies fractional Kelly (f=0.25) for position sizing. No Kelly calculation exists anywhere in the codebase. Quantity is hardcoded to `50` (one lot) everywhere.

**Rating: 2/10** — The LLM integration is structurally correct but the token budget makes it non-functional in practice, and strike/sizing logic is missing entirely.

---

### 4.3 Risk Verification (Verification Agent)

**Implemented:** 4 checks with a linear penalty score.

**Architecture promised:** Full Greeks validation, margin sufficiency, liquidity check, IV surface consistency.

**Gap analysis:**

The four implemented checks are:
1. Empty legs check
2. `max_loss > risk_budget` check
3. Projected delta > `max_net_delta` (1500) check
4. Margin utilization > 65% check

Score is computed as `1.0 - 0.25 * len(findings)`. With 4 findings, score = 0.0; with 0, score = 1.0. This linear model has no concept of severity weighting. A delta breach of 1,501 (just 1 over the limit) and a delta breach of 10,000 both contribute identically to the score.

Missing checks that materially affect risk:
- No validation that `strike != 0`
- No gamma/vega/theta validation
- No contract expiry validation (expired options can still pass)
- No liquidity check (bid-ask spread, open interest)
- No check that buy and sell legs are properly paired for defined-risk strategies
- No SPAN margin validation (the margin estimate in the executor is `entry_price × quantity × 0.15`, which is not how NSE SPAN margin works)

**Rating: 3/10** — Basic sanity checks present, but the absence of strike/Greeks/liquidity validation means dangerous trades can pass.

---

### 4.4 Orchestrator Logic

**Implemented:** Approval token validation, delta/vega/margin guardrails, workflow state machine.

**Architecture promised:** Same.

**Gap analysis:**

The orchestrator is one of the better-implemented components. Token-gated approval, risk guardrails, and the workflow state machine are all present and functional. The primary weakness here is that the inputs it validates (portfolio state, projected delta) are always the hardcoded zero values from BUG-05, making the guardrails effectively inert.

**Rating: 6/10** — Structurally sound, undermined by upstream inputs.

---

### 4.5 Trade Execution Logic

**Implemented:** Polling loop, Groww + yfinance price fetching, paper trade recording, Telegram notification.

**Architecture promised:** Same (paper trading).

**Gap analysis:**

Margin calculation is not SPAN-compliant:
```python
margin_used = entry_price * quantity * 0.15
```
NSE SPAN margin for options is calculated per-position, accounting for the net delta and gamma exposure of the entire portfolio. The 15% flat rate is an approximation that can be off by 2x–5x depending on the strategy.

`TELEGRAM_CHAT_ID` defaults to a hardcoded literal (`1824313419`) with only a log warning if the environment variable is not set. Alerts will be sent to this hardcoded ID if the environment variable is misconfigured.

The circuit breaker resets on every process restart (in-memory), so it provides no protection across the failure modes that matter most: repeated crashes and restarts.

**Rating: 4/10** — Functional for basic paper trading record-keeping; margin math and circuit breaker persistence need work.

---

## 5. Reliability Analysis

### 5.1 State Persistence

**Severity: HIGH**

The premarket workflow uses `InMemoryWorkflowRepository` and `InMemoryBus`. All workflow state is lost when the process exits. In production (even paper trading), a crash between trade plan generation and approval means the plan is gone. The architecture specifies PostgreSQL-backed persistence; this has not been implemented.

The circuit breaker (tracks consecutive gateway failures) is also in-memory. A process that crashes after 1 gateway failure will start fresh with `failure_count=0` on restart, defeating its purpose.

### 5.2 Error Handling and Swallowed Exceptions

**Severity: HIGH**

Several critical failure paths are silently swallowed:

In `process_workflows.py`, memory persistence failures are caught and logged but execution continues:
```python
except Exception as e:
    logger.error(f"Failed to persist memory: {e}")
    # continues silently
```

When the LLM output fails validation, the repair attempt also commonly fails (same token budget), and the system falls back to `strike=0` without surfacing this as an error to the operator. From the outside, it looks like the agent produced a trade plan; from the inside, it produced a placeholder.

### 5.3 Sequential Strategy Processing

**Severity: MEDIUM**

`run_premarket_workflow.py` processes 7 strategies in a sequential `for` loop:
```python
for symbol, strategy in strategies:
    result = await process_strategy(symbol, strategy, ...)
```

The architecture document and the backtest script both use `asyncio.gather()` for parallel execution. Running 7 strategies sequentially means the premarket workflow takes 7× longer than necessary. In a tight pre-open window (e.g., before 9:25 AM IST), this can cause the workflow to run into the avoid window before all strategies are evaluated.

### 5.4 HTTP Client Inconsistency

**Severity: LOW**

The codebase uses `httpx` (async HTTP client) in most places and `aiohttp` in `paper_trading_auto_approve.py` for Telegram notifications. Having two HTTP client libraries increases the dependency surface and creates inconsistent retry/timeout behavior.

### 5.5 Summary: Reliability Rating

| Issue | Severity | Impact |
|---|---|---|
| Core approval payload mismatch | CRITICAL | No trades execute |
| InMemory state, no persistence | HIGH | Workflows lost on restart |
| max_tokens=260 (LLM truncation) | HIGH | Strike=0 fallback is the norm |
| Hardcoded portfolio state | HIGH | Risk limits not enforced |
| Sequential strategy processing | MEDIUM | Premarket timeout risk |
| In-memory circuit breaker | MEDIUM | No cross-restart protection |
| Swallowed exceptions | MEDIUM | Silent degradation |
| Hardcoded fallback prices | MEDIUM | Incorrect P&L records |

**Reliability Rating: 3 / 10**

The system runs without crashing but does not accomplish its stated purpose. Most of the failures are silent — the logs will show "workflow created," "verification passed," "approval attempted" — but no trades are ever actually approved. An operator watching the logs would not immediately see that the auto-approver is failing on every single call.

---

## 6. Security Analysis

### 6.1 Strengths

**API Key Authentication (GOOD)**
All five agent routers are protected by `Depends(verify_api_key)` at the gateway level. The key is loaded from environment variable, not hardcoded. An absent key causes HTTP 500 (server misconfiguration is surfaced); a wrong key causes HTTP 401. This is correct behavior.

**SQL Injection Prevention (GOOD)**
Per `SECURITY_FIXES_SUMMARY.md`, all SQL queries now use parameterized statements (`?` placeholders). The previous `.format(days)` interpolation in `pnl_tracker.py` has been removed. SQLite connections use 10-second timeouts and WAL journal mode. This is a meaningful improvement.

**Secure Logging (GOOD)**
`SecureLogger` applies regex-based redaction before every log write. Patterns cover passwords, tokens, API keys, bearer headers, and database URLs. `AuditLogger` provides structured security event logging with IP, user-agent, and path context.

**Security Headers (GOOD)**
`SecurityHeadersMiddleware` adds `X-Content-Type-Options`, `X-Frame-Options`, `X-XSS-Protection`, `Strict-Transport-Security`, `Content-Security-Policy`, `Referrer-Policy`, and `Permissions-Policy` to every response. This is a complete and correct set of defensive headers.

**Input Validation (GOOD)**
`validate_symbol()`, `validate_date_range()`, `validate_limit()`, and `validate_offset()` functions have been added to all four relevant modules. Symbol format is validated to 2–20 alphanumeric characters; date ranges are checked against a 90-day maximum.

---

### 6.2 Weaknesses

**Double Authentication (MEDIUM)**
The gateway applies `Depends(verify_api_key)` to all routers, but `agents/orchestrator/main.py` also has its own `verify_api_key = orchestrator_verify_api_key` dependency applied at the router level. Every request to the orchestrator is authenticated twice. This is not a security vulnerability but indicates the security model is not well-understood: if the gateway is the sole entry point, agents should trust the gateway and not re-authenticate.

**In-Memory Rate Limiting (MEDIUM)**
`shared/security.py` contains `RateLimitMiddleware` with an in-memory `dict[str, list[float]]`. This resets on every restart and does not work across multiple processes or instances. The gateway uses `slowapi` (which supports Redis backends) — the in-memory middleware in `shared/security.py` should be removed to avoid false confidence.

**X-Forwarded-For Without Validation (MEDIUM)**
Both `RateLimitMiddleware` and `AuditLogger` use the first element of `X-Forwarded-For` as the client IP without validation:
```python
client_ip = forwarded.split(',')[0].strip()
```
An attacker can spoof this header to bypass rate limiting or impersonate a trusted IP in audit logs. Rate limiting should use the socket-level remote address for enforcement and `X-Forwarded-For` only for logging.

**Hardcoded Telegram Chat ID (LOW)**
```python
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID', '1824313419')
```
This hardcodes a specific user's Telegram ID as the fallback. If the environment variable is not set (e.g., in a developer's local run), alerts are sent to this hardcoded ID rather than failing loudly. The correct behavior is to raise an error if `TELEGRAM_CHAT_ID` is not configured.

**No Authentication on `/healthz` Rate Limit** (LOW)
The health endpoint is rate-limited to 100/minute per IP, which is reasonable. However, the endpoint itself leaks the service name (`"service": "gateway"`) without authentication. This is a minor information disclosure.

**CORS Configuration (LOW)**
`add_security_middleware()` in `shared/security.py` accepts `allow_credentials=True` along with `allow_origins=cors_origins`. If `cors_origins` is set to `["*"]` (wildcard), this combination is rejected by browsers — but if set to specific origins, `allow_credentials=True` means cookies and auth headers are allowed cross-origin. This should be documented clearly, as misconfiguration here can open CSRF vectors.

---

### 6.3 Summary: Security Rating

| Control | Status | Notes |
|---|---|---|
| API key authentication | ✅ PASS | All routes protected |
| SQL injection prevention | ✅ PASS | Parameterized queries |
| Sensitive data in logs | ✅ PASS | SecureLogger redacts |
| Security headers | ✅ PASS | Complete set |
| Input validation | ✅ PASS | Symbol, date, limit validated |
| Rate limiting | ⚠️ PARTIAL | Gateway: good (slowapi); shared middleware: in-memory only |
| IP validation | ⚠️ PARTIAL | X-Forwarded-For spoofable |
| Secrets management | ⚠️ PARTIAL | Hardcoded Telegram chat ID |
| Double authentication | ⚠️ DESIGN ISSUE | Orchestrator re-authenticates |

**Security Rating: 6 / 10**

Security is the strongest dimension of this project. The foundational controls (authentication, SQL safety, logging) are in place. The weaknesses are in the correctness of specific controls (in-memory rate limiting, header spoofing) rather than wholesale absence of security thinking.

---

## 7. Architecture vs. Implementation Gap

The `system-architecture.md` document describes a significantly more sophisticated system than what is implemented. This gap is documented here not as a criticism but as a roadmap of what remains to be built.

| Feature | Architecture Specification | Current Implementation |
|---|---|---|
| Regime classification | HMM with 6 states, sequential probability updates | Rule-based thresholds, 4 regimes, no memory |
| IV surface | SABR model calibration | Not implemented |
| Position sizing | Fractional Kelly (f=0.25) | Hardcoded quantity=50 (1 lot) |
| Messaging | Kafka for audit, Redis pub/sub | InMemoryBus |
| Workflow persistence | PostgreSQL / Redis-backed | InMemoryWorkflowRepository |
| Portfolio state | Real-time delta/vega/margin tracking | Hardcoded zeros |
| Strike selection | IV surface + risk-reward optimization | Not implemented (strike=0 fallback) |
| Global context | US/EU market data influencing regime | Fetched but not used in evaluation |
| Circuit breaker | Persistent, distributed | Per-process in-memory |
| LLM token budget | Sufficient for complex JSON output | 260 tokens (insufficient) |

The architecture document is aspirational and clearly describes a production-grade system. The current codebase represents roughly the first 30–40% of that vision, with the most critical gaps in regime classification, strike resolution, position sizing, and state persistence.

---

## 8. Ratings Summary

### Reliability: 3 / 10

The agent cannot accomplish its primary goal (executing auto-approved paper trades) due to the contract mismatch bug. Secondary issues (in-memory state, token truncation, hardcoded portfolio state) would cause unreliable behavior even if the primary bug were fixed. The system degrades silently — most failures produce no exception, just a quietly wrong result.

### Security: 6 / 10

The security foundation is solid. API key authentication, parameterized SQL, secure logging, and security headers are all correctly implemented. The deductions come from in-memory rate limiting (false confidence), spoofable IP headers, hardcoded Telegram ID, and double authentication. These are real issues but none is catastrophic for a paper trading system.

### Trading Logic: 3 / 10

The trading logic as implemented does not yet constitute a real trading agent. Strikes are never resolved to real NSE contracts, position sizing ignores the Kelly criterion, regime classification has no sequential memory, the verification agent does not check strikes or Greeks, and portfolio state is always zero so risk limits are never enforced against real positions. The architectural vision is sound; the implementation has not yet realized it.

---

## 9. Priority Fix List

Listed in order of impact-to-effort ratio:

**P0 — Fix the approval payload (1–2 hours)**
In `paper_trading_auto_approve.py`: (1) After creating a workflow, fetch the workflow record to retrieve the `approval_token`. (2) Change the approval POST body to `WorkflowApproveRequest(approve=True, approval_token=<fetched_token>, reason=...)`. This single fix unblocks the entire auto-approval flow.

**P1 — Increase LLM token budget (5 minutes)**
Change `max_tokens=260` to `max_tokens=1024` (minimum) in `agents/drafting/service.py`. Change `max_tokens=420` to `max_tokens=800` in `process_workflows.py`. Test that full JSON trade plans are produced without truncation.

**P1 — Fix `max_pain=None` type violation (30 minutes)**
Guard the `features` dict construction in `run_premarket_workflow.py` to exclude `max_pain` when it is `None`, or cast it to `0.0` with a warning. This prevents a validation crash on every run where Groww data is unavailable.

**P1 — Implement real strike resolution (1–3 days)**
The drafting agent needs access to an options chain (via Groww, Zerodha, or NSE API) to select strikes at target delta values (e.g., 0.3 delta for a short strangle leg). Until strikes are real, all trade plans are fictional regardless of how good the strategy logic is.

**P2 — Persist workflow state (2–4 days)**
Replace `InMemoryWorkflowRepository` with a SQLite or PostgreSQL-backed implementation. This is essential for any scenario where the premarket runner does not complete in a single uninterrupted run.

**P2 — Load real portfolio state before each run (1–2 days)**
Query `pnl_tracker.py` or `unified_trade_manager.py` at the start of each premarket run to compute `net_delta`, `net_vega_pct`, `margin_utilization`, and `daily_pnl_pct` from actual open positions. Pass these real values in `PortfolioStatePayload`.

**P2 — Fix X-Forwarded-For rate limiting (2 hours)**
Use socket-level `request.client.host` for rate limit enforcement. Use `X-Forwarded-For` only for logging. This closes the IP spoofing bypass.

**P3 — Fix hardcoded Telegram chat ID (15 minutes)**
Change the default from `'1824313419'` to `None` and raise a `ValueError` at startup if the environment variable is not configured.

**P3 — Parallelize strategy processing (2 hours)**
Replace the sequential `for` loop in `run_premarket_workflow.py` with `asyncio.gather(*[process_strategy(...) for ...])` to match the backtest implementation.

**P3 — Fix dead code in `time_windows.py` (1 hour)**
Either implement `LAST_HOUR` handling in `get_market_phase()` (14:30–15:30 IST) or remove it from the enum to avoid caller confusion.

**P3 — Fix missing `Optional` import in `market_symbols.py` (5 minutes)**
Add `from typing import Optional` at the top of the file.

---

*This report was produced through static analysis only. No code was modified. All line number references and code excerpts are from the files as read during analysis.*
