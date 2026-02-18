#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import date, datetime, timedelta, timezone

import yfinance as yf

from agents.drafting.service import DraftingService
from agents.orchestrator.service import OrchestratorService
from agents.perception.service import PerceptionService
from agents.translation.service import TranslationService
from agents.verification.service import VerificationService
from shared.adapters.in_memory import InMemoryMemoryStore
from shared.config import get_settings
from shared.contracts import (
    DraftingPlanRequest,
    OrchestratorDecisionRequest,
    PerceptionEvaluateRequest,
    PortfolioStatePayload,
    TranslationNarrateRequest,
    VerificationAuditRequest,
    WorkflowStartRequest,
)
from shared.messaging import InMemoryBus
from shared.option_tradability import run_contract_tradability_pass
from shared.runtime import get_llm_client, get_market_data_provider
from workflows.repository import InMemoryWorkflowRepository


def next_thursday_list(count: int = 4) -> list[str]:
    expiries: list[str] = []
    today = date.today()
    for i in range(0, 90):
        d = today + timedelta(days=i)
        if d.weekday() == 3:
            expiries.append(d.isoformat())
            if len(expiries) >= count:
                break
    return expiries


async def fetch_yf_context() -> dict:
    mapping = {
        "NIFTY": "^NSEI",
        "BANKNIFTY": "^NSEBANK",
        "INDIAVIX": "^INDIAVIX",
    }
    out: dict = {}
    for label, sym in mapping.items():
        # Run synchronous yfinance in thread pool to avoid blocking
        def fetch_ticker_data(symbol):
            ticker = yf.Ticker(symbol)
            daily = ticker.history(period="10d", interval="1d", auto_adjust=False)
            intraday = ticker.history(period="5d", interval="5m", auto_adjust=False)
            return daily, intraday
        
        daily, intraday = await asyncio.to_thread(fetch_ticker_data, sym)
        
        prior = daily.iloc[-2] if len(daily) >= 2 else daily.iloc[-1]
        latest = daily.iloc[-1]
        latest_price = float(intraday["Close"].dropna().iloc[-1]) if not intraday.empty else float(latest["Close"])

        out[label] = {
            "prior_date": str(daily.index[-2].date() if len(daily) >= 2 else daily.index[-1].date()),
            "latest_date": str(daily.index[-1].date()),
            "prior_open": float(prior["Open"]),
            "prior_high": float(prior["High"]),
            "prior_low": float(prior["Low"]),
            "prior_close": float(prior["Close"]),
            "latest_close": float(latest["Close"]),
            "latest_price": latest_price,
            "latest_ts": str(intraday.index[-1]) if not intraday.empty else str(daily.index[-1]),
        }
    return out


async def first_populated_chain(provider, underlyings: list[str], expiries: list[str]) -> tuple[str, str, dict] | None:
    for underlying in underlyings:
        for expiry in expiries:
            try:
                chain = await provider.fetch_option_chain(underlying, expiry)
            except Exception:
                continue
            strikes = chain.get("strikes") if isinstance(chain, dict) else None
            if isinstance(strikes, dict) and len(strikes) > 0:
                return underlying, expiry, chain
            if isinstance(strikes, list) and len(strikes) > 0:
                return underlying, expiry, chain
    return None


async def run(capital_inr: int = 2000, per_strategy_timeout: int = 120) -> dict:
    get_settings.cache_clear()
    get_market_data_provider.cache_clear()
    get_llm_client.cache_clear()

    settings = get_settings()
    provider = get_market_data_provider()
    llm = get_llm_client()

    if type(llm).__name__ != "ZAIClient":
        raise RuntimeError(f"Expected ZAIClient, got {type(llm).__name__}")

    expiries = next_thursday_list(4)
    primary_expiry = expiries[0]

    groww_snap = await asyncio.wait_for(provider.snapshot(["NIFTY", "BANKNIFTY"], expiry=primary_expiry), timeout=60)
    yf_context = await asyncio.wait_for(fetch_yf_context(), timeout=60)

    snap_map = {row.get("symbol"): row for row in groww_snap}
    nifty_quote = snap_map.get("NIFTY", {}).get("quote", {})
    banknifty_quote = snap_map.get("BANKNIFTY", {}).get("quote", {})

    nifty_prior_close = yf_context["NIFTY"]["prior_close"]
    nifty_last = float(nifty_quote.get("last_price") or yf_context["NIFTY"]["latest_price"])
    nifty_gap_pct = ((nifty_last - nifty_prior_close) / nifty_prior_close) * 100 if nifty_prior_close else 0.0

    vix_prior = yf_context["INDIAVIX"]["prior_close"]
    vix_latest = yf_context["INDIAVIX"]["latest_close"]
    vix_jump = (vix_latest - vix_prior) / vix_prior if vix_prior else 0.0

    implied_vol = float(nifty_quote.get("implied_volatility") or 0.0)
    iv_percentile = min(0.98, max(0.35, 0.50 + max(vix_jump, 0.0) + implied_vol / 1000.0))
    pcr = 1.08 if nifty_gap_pct < 0 else 0.95
    trend_strength = min(0.95, abs(nifty_gap_pct) / 2.0 + 0.2)
    realized_vol = min(0.6, 0.12 + abs(nifty_gap_pct) / 10.0)

    class RuntimeMarketProvider:
        async def snapshot(self, symbols: list[str], expiry: str | None = None):
            rows = []
            for sym in symbols:
                quote = snap_map.get(sym, {}).get("quote", {})
                oc = snap_map.get(sym, {}).get("option_chain", {})
                rows.append(
                    {
                        "symbol": sym,
                        "timestamp": int(datetime.now(timezone.utc).timestamp()),
                        "quote": {
                            "ltp": float(quote.get("last_price") or yf_context[sym]["latest_price"]),
                            "change_pct": float(quote.get("day_change_perc") or nifty_gap_pct),
                        },
                        "option_chain": {
                            "expiry": expiry,
                            "pcr": pcr,
                            "iv_percentile": iv_percentile,
                            "raw_strikes_empty": isinstance(oc.get("strikes"), dict) and len(oc.get("strikes", {})) == 0,
                        },
                    }
                )
            return rows

    bus = InMemoryBus()
    memory = InMemoryMemoryStore()

    perception = PerceptionService(RuntimeMarketProvider(), memory, bus)
    drafting = DraftingService(llm, memory, bus)
    verification = VerificationService(memory, bus, settings)
    orchestrator = OrchestratorService(InMemoryWorkflowRepository(), bus, settings)
    translation = TranslationService(llm, memory, bus)
    await orchestrator.init()

    perception_result = await asyncio.wait_for(
        perception.evaluate(
            PerceptionEvaluateRequest(
                symbols=["NIFTY"],
                timeframe="intraday",
                expiry=primary_expiry,
                features={
                    "realized_vol": realized_vol,
                    "iv_percentile": iv_percentile,
                    "pcr": pcr,
                    "trend_strength": trend_strength,
                },
            )
        ),
        timeout=40,
    )

    strategy_specs = [
        {"name": "ATM Momentum Long Call", "bias": "bullish", "risk_budget": 260, "intent": "BALANCE_BREAKOUT long only after close confirmation and wrong-fast stop."},
        {"name": "ATM Breakdown Long Put", "bias": "bearish", "risk_budget": 260, "intent": "REJECTION and continuation put scalp with hard invalidation."},
        {"name": "Bull Call Debit Spread", "bias": "bullish", "risk_budget": 300, "intent": "Defined-risk bullish debit spread for reversal continuation."},
        {"name": "Bear Put Debit Spread", "bias": "bearish", "risk_budget": 300, "intent": "Defined-risk bearish debit spread aligned to downtrend."},
        {"name": "Long Straddle ORB", "bias": "neutral", "risk_budget": 320, "intent": "Opening range breakout volatility expansion setup."},
        {"name": "Long Strangle Event Reaction", "bias": "neutral", "risk_budget": 280, "intent": "Lower-cost convexity setup for sharp move continuation."},
        {"name": "Micro Iron Fly", "bias": "neutral", "risk_budget": 240, "intent": "Premium-capture test only when movement compresses and liquidity is strong."},
    ]

    portfolio_state = PortfolioStatePayload(
        portfolio_id="paper-2000",
        net_delta=0.0,
        net_vega_pct=0.01,
        margin_utilization=0.10,
        daily_pnl_pct=0.0,
    )

    runs: list[dict] = []
    for spec in strategy_specs:
        record = {
            "candidate": spec["name"],
            "requested_bias": spec["bias"],
            "risk_budget": spec["risk_budget"],
        }
        try:
            draft = await asyncio.wait_for(
                drafting.plan(
                    DraftingPlanRequest(
                        symbol="NIFTY",
                        bias=spec["bias"],
                        time_horizon="intraday",
                        risk_budget=spec["risk_budget"],
                        intent=spec["intent"],
                        regime_context=perception_result.regime_event.payload,
                        portfolio_state=portfolio_state,
                    )
                ),
                timeout=per_strategy_timeout,
            )
            audit = await asyncio.wait_for(
                verification.audit(
                    VerificationAuditRequest(
                        trade_plan=draft.trade_plan,
                        portfolio_state=portfolio_state,
                    )
                ),
                timeout=30,
            )
            wf = await asyncio.wait_for(orchestrator.start_workflow(WorkflowStartRequest(payload={"candidate": spec["name"]})), timeout=15)
            decision = await asyncio.wait_for(
                orchestrator.decide(
                    OrchestratorDecisionRequest(
                        workflow_id=wf.workflow_id,
                        trade_plan=draft.trade_plan,
                        audit=audit.audit,
                        portfolio_state=portfolio_state,
                    )
                ),
                timeout=30,
            )

            rr = round(draft.trade_plan.expected_return / draft.trade_plan.max_loss, 2) if draft.trade_plan.max_loss else None
            record.update(
                {
                    "status": "ok",
                    "draft_strategy": draft.trade_plan.strategy,
                    "plan_id": draft.trade_plan.plan_id,
                    "confidence": draft.trade_plan.confidence,
                    "max_loss": draft.trade_plan.max_loss,
                    "expected_return": draft.trade_plan.expected_return,
                    "risk_reward": rr,
                    "audit_decision": audit.audit.decision.value,
                    "audit_score": audit.audit.score,
                    "audit_findings": audit.audit.findings,
                    "orchestrator_status": decision.status.value,
                    "approval_required": decision.approval_required,
                    "reason": decision.reason,
                }
            )
        except Exception as exc:
            record.update({"status": "error", "error_type": type(exc).__name__, "error": str(exc)})

        runs.append(record)

    ok_runs = [r for r in runs if r.get("status") == "ok"]
    ranked = sorted(
        ok_runs,
        key=lambda x: (
            1 if x.get("audit_decision") == "pass" else 0,
            x.get("risk_reward") or 0,
            x.get("confidence") or 0,
        ),
        reverse=True,
    )

    tradability_result: dict | None = None
    tradability_source: dict | None = None
    populated = await first_populated_chain(provider, ["NIFTY", "BANKNIFTY", "FINNIFTY", "SENSEX"], expiries)
    if populated:
        selected_underlying, selected_expiry, _ = populated
        tradability_result = await run_contract_tradability_pass(
            provider,
            underlying=selected_underlying,
            expiry=selected_expiry,
            spread_threshold_pct=0.30,
            strike_window=5,
        )
        tradability_source = {"underlying": selected_underlying, "expiry": selected_expiry}
    else:
        tradability_result = {
            "status": "INSUFFICIENT_DATA",
            "missing_fields": ["option_chain.strikes (all monitored underlyings/expiries empty)"],
            "shortlist": [],
            "rejects": [],
        }

    try:
        translated = await asyncio.wait_for(
            translation.narrate(
                TranslationNarrateRequest(
                    audience="trader",
                    context={
                        "capital_inr": capital_inr,
                        "top_candidates": ranked[:3],
                        "regime": perception_result.regime_event.payload,
                        "market": {
                            "nifty_last": nifty_last,
                            "nifty_gap_pct": nifty_gap_pct,
                            "indiavix_latest": vix_latest,
                        },
                        "tradability": tradability_result,
                    },
                )
            ),
            timeout=70,
        )
        translation_payload = {
            "summary": translated.narrative.summary,
            "details": translated.narrative.details,
            "actions": translated.narrative.actions,
        }
    except Exception as exc:
        translation_payload = {"error": str(exc), "error_type": type(exc).__name__}

    return {
        "run_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "paper_observation_real_zai",
        "llm_client": type(llm).__name__,
        "groww_provider": type(provider).__name__,
        "market_summary": {
            "nifty_last": nifty_last,
            "nifty_gap_pct_vs_prior_close": nifty_gap_pct,
            "banknifty_last": float(banknifty_quote.get("last_price") or yf_context["BANKNIFTY"]["latest_price"]),
            "indiavix_latest_close": vix_latest,
        },
        "perception_regime": perception_result.regime_event.payload,
        "strategy_trials": runs,
        "ranked_top3": ranked[:3],
        "tradability_source": tradability_source,
        "tradability_pass": tradability_result,
        "translation": translation_payload,
        "risk_policy": {
            "capital_inr": capital_inr,
            "max_loss_per_trade_inr": 320,
            "daily_max_loss_inr": 600,
            "trade_count_cap": 5,
            "execution": "human_approval_required",
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run pre-market multi-agent workflow with real Z.AI")
    parser.add_argument("--capital", type=int, default=2000)
    parser.add_argument("--per-strategy-timeout", type=int, default=120)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    result = asyncio.run(run(capital_inr=args.capital, per_strategy_timeout=args.per_strategy_timeout))
    print(json.dumps(result, indent=2, default=str))
