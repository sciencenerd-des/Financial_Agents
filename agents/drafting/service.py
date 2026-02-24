from __future__ import annotations

import json

from pydantic import ValidationError

from shared.adapters.base import LLMClient, MemoryStore
from shared.contracts import (
    AgentName,
    DraftingPlanRequest,
    DraftingPlanResponse,
    LLMGenerateRequest,
    LLMMessage,
    MemoryMetadata,
    MemoryRecordInput,
    MemorySearchInput,
    PortfolioStatePayload,
    Priority,
    TradeLeg,
    TradePlanPayload,
    new_event,
)
from shared.messaging import MessageBus
from agents.drafting.strategy_selector import StrategySelector
from agents.drafting.strike_selector import StrikeSelector
from agents.drafting.position_sizer import PositionSizer


class DraftingService:
    _DRAFT_RESPONSE_SCHEMA: dict = {
        "type": "object",
        "properties": {
            "strategy": {"type": "string"},
            "entry_conditions": {"type": "array", "items": {"type": "string"}},
            "exit_conditions": {"type": "array", "items": {"type": "string"}},
            "rationale": {"type": "string"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "required": ["strategy", "entry_conditions", "exit_conditions", "rationale", "confidence"],
        "additionalProperties": False,
    }

    def __init__(self, llm: LLMClient, memory_store: MemoryStore, bus: MessageBus) -> None:
        self._llm = llm
        self._memory_store = memory_store
        self._bus = bus
        self._strategy_selector = StrategySelector()
        self._strike_selector = StrikeSelector()
        self._position_sizer = PositionSizer()

    async def plan(self, request: DraftingPlanRequest) -> DraftingPlanResponse:
        context_memories = await self._memory_store.search(
            MemorySearchInput(namespace="mem/shared/*", query=request.symbol, limit=3)
        )

        llm_response = await self._llm.generate(
            LLMGenerateRequest(
                messages=self._build_messages(request, context_memories),
                response_schema=self._DRAFT_RESPONSE_SCHEMA,
                temperature=0.0,
                max_tokens=1024,  # FIX (BUG-03): Increased from 260 to 1024 for complete JSON
                idempotency_key=request.correlation_id,
            )
        )

        plan = self._build_trade_plan(request, llm_response.content)
        reasoning_trace = json.dumps(llm_response.raw)[:2000]

        event = new_event(
            source_agent=AgentName.DRAFTING,
            target_agent=AgentName.VERIFICATION,
            topic="trade.plan",
            correlation_id=request.correlation_id,
            payload=plan.model_dump(mode="json"),
            confidence=plan.confidence,
            priority=Priority.HIGH,
        )
        await self._bus.publish(event.topic, event)

        await self._memory_store.add(
            MemoryRecordInput(
                namespace=f"mem/drafting/{plan.plan_id}",
                content=f"Drafted {plan.strategy} plan for {plan.symbol} with confidence={plan.confidence:.2f}",
                metadata=MemoryMetadata(
                    agent=AgentName.DRAFTING.value,
                    symbol=plan.symbol,
                    strategy=plan.strategy,
                    timeframe=plan.time_horizon,
                    confidence=plan.confidence,
                    ttl=86_400,
                ),
            )
        )
        await self._memory_store.add(
            MemoryRecordInput(
                namespace=f"mem/shared/{plan.symbol}-plan",
                content=f"Plan {plan.plan_id}: {plan.strategy}; max_loss={plan.max_loss}",
                metadata=MemoryMetadata(
                    agent=AgentName.DRAFTING.value,
                    symbol=plan.symbol,
                    strategy=plan.strategy,
                    timeframe=plan.time_horizon,
                    confidence=plan.confidence,
                    ttl=43_200,
                ),
            )
        )

        return DraftingPlanResponse(
            correlation_id=request.correlation_id,
            event=event,
            trade_plan=plan,
            reasoning_trace=reasoning_trace,
        )

    def _build_messages(self, request: DraftingPlanRequest, memories: list) -> list[LLMMessage]:
        memories_blob = "\n".join(f"- {m.content[:140]}" for m in memories) or "- none"
        regime = request.regime_context or {}
        regime_summary = {
            "regime": regime.get("regime"),
            "confidence": regime.get("confidence"),
            "iv_percentile": (regime.get("features") or {}).get("iv_percentile"),
            "trend_strength": (regime.get("features") or {}).get("trend_strength"),
            "pcr": (regime.get("features") or {}).get("pcr"),
        }
        system_prompt = (
            "You are a low-latency derivatives drafting agent. "
            "Output strict compact JSON only with keys: strategy, entry_conditions, exit_conditions, rationale, confidence."
        )
        user_prompt = (
            f"Symbol: {request.symbol}\n"
            f"Bias: {request.bias}\n"
            f"Horizon: {request.time_horizon}\n"
            f"Risk budget: {request.risk_budget}\n"
            f"Intent: {request.intent[:220]}\n"
            f"Regime summary: {regime_summary}\n"
            f"Shared memories:\n{memories_blob}\n"
            "Keep each condition short. Focus on wrong-fast invalidation and defined risk."
        )
        return [LLMMessage(role="system", content=system_prompt), LLMMessage(role="user", content=user_prompt)]

    def _build_trade_plan(self, request: DraftingPlanRequest, llm_content: dict) -> TradePlanPayload:
        fallback = self._quantitative_plan(request, llm_content)
        try:
            return TradePlanPayload(**fallback)
        except ValidationError:
            repaired = self._quantitative_plan(request, {})
            return TradePlanPayload(**repaired)

    @staticmethod
    def _calculate_atm_strike(symbol: str, current_price: float) -> float:
        """Calculate ATM strike based on current price and symbol's strike interval."""
        strike_intervals = {'NIFTY': 50, 'BANKNIFTY': 100, 'FINNIFTY': 50}
        interval = strike_intervals.get(symbol.upper(), 50)
        return round(current_price / interval) * interval

    def _quantitative_plan(self, request: DraftingPlanRequest, llm_content: dict) -> dict:
        """Build a trade plan using the quantitative pipeline."""
        # --- Strategy selection ---
        regime = (request.regime_context or {}).get("regime", "Unknown")
        rec = self._strategy_selector.select(
            bias=request.bias,
            regime=regime,
            horizon=request.time_horizon,
        )
        strategy = str(llm_content.get("strategy") or rec.strategy)

        # --- Conditions from LLM or defaults ---
        entry_conditions = llm_content.get("entry_conditions") or [
            "Regime remains aligned for 2 consecutive checks",
            "Bid/ask spread below threshold",
        ]
        exit_conditions = llm_content.get("exit_conditions") or [
            "Take profit at target",
            "Stop on thesis invalidation",
            "Exit before expiry risk window",
        ]
        base_confidence = float(llm_content.get("confidence", 0.65))
        confidence = max(0.3, min(base_confidence + rec.confidence_modifier, 0.95))

        # --- Price & ATM ---
        current_price = 0.0
        if request.regime_context:
            current_price = (
                request.regime_context.get('spot_price', 0.0) or
                request.regime_context.get('last_price', 0.0) or
                request.regime_context.get('price', 0.0) or
                (request.regime_context.get('features', {}).get('last_price', 0.0))
            )
        if current_price <= 0:
            defaults = {'NIFTY': 25400, 'BANKNIFTY': 52400, 'FINNIFTY': 23400}
            current_price = defaults.get(request.symbol.upper(), 20000)

        atm_strike = self._calculate_atm_strike(request.symbol, current_price)

        # --- Strike selection (if chain data available) ---
        chain = (request.regime_context or {}).get("option_chain", {})
        strikes_list = chain.get("strikes", [])
        ivs_list = chain.get("ivs", [])
        oi_list = chain.get("call_oi", [])
        tte = chain.get("time_to_expiry", 7 / 365)

        is_call = request.bias != "bearish"

        if strikes_list and ivs_list and len(strikes_list) >= 3:
            spread = self._strike_selector.select_spread_strikes(
                spot=current_price, strikes=strikes_list, ivs=ivs_list,
                oi=oi_list or None, is_call=is_call, tte=tte,
            )
            long_strike = spread["long"].strike
            short_strike = spread["short"].strike
        else:
            long_strike = atm_strike
            short_strike = atm_strike + 100 if is_call else atm_strike - 100

        # --- Position sizing ---
        risk_per_lot = abs(long_strike - short_strike) * 50  # lot_size=50 for NIFTY
        if risk_per_lot <= 0:
            risk_per_lot = 5000  # fallback

        portfolio = request.portfolio_state or PortfolioStatePayload()
        capital = request.risk_budget * 20  # rough capital estimate from risk budget
        sizing = self._position_sizer.calculate_size(
            capital=max(capital, 100_000),
            risk_per_lot=risk_per_lot,
            current_heat_pct=portfolio.margin_utilization * 100,
        )
        qty = max(sizing.lots * 50, 50)  # at least 1 lot of 50

        # --- Legs ---
        long_leg = TradeLeg(
            action="buy",
            instrument="call" if is_call else "put",
            strike=long_strike,
            quantity=qty,
            delta=0.35,
        )
        short_leg = TradeLeg(
            action="sell",
            instrument="call" if is_call else "put",
            strike=short_strike,
            quantity=qty,
            delta=-0.20,
        )

        if request.bias == "neutral":
            long_leg = TradeLeg(action="buy", instrument="call", strike=atm_strike + 100, quantity=qty, delta=0.25)
            short_leg = TradeLeg(action="buy", instrument="put", strike=atm_strike - 100, quantity=qty, delta=-0.25)

        return {
            "symbol": request.symbol,
            "bias": request.bias,
            "strategy": strategy,
            "time_horizon": request.time_horizon,
            "risk_budget": request.risk_budget,
            "entry_conditions": [str(x) for x in entry_conditions],
            "exit_conditions": [str(x) for x in exit_conditions],
            "legs": [long_leg.model_dump(), short_leg.model_dump()],
            "max_loss": round(sizing.total_risk or request.risk_budget * 0.95, 2),
            "expected_return": round(request.risk_budget * 1.6, 2),
            "confidence": confidence,
            "rationale": str(llm_content.get("rationale") or f"{rec.rationale}; {sizing.rationale}"),
        }
