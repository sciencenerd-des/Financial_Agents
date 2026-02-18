from __future__ import annotations

from typing import Any

from shared.adapters.base import MarketDataProvider, MemoryStore
from shared.contracts import (
    AgentName,
    EventEnvelope,
    MemoryMetadata,
    MemoryRecordInput,
    PerceptionEvaluateRequest,
    PerceptionEvaluateResponse,
    Priority,
    new_event,
)
from shared.messaging import MessageBus


class PerceptionService:
    def __init__(self, market_data: MarketDataProvider, memory_store: MemoryStore, bus: MessageBus) -> None:
        self._market_data = market_data
        self._memory_store = memory_store
        self._bus = bus

    async def evaluate(self, request: PerceptionEvaluateRequest) -> PerceptionEvaluateResponse:
        snapshots = await self._market_data.snapshot(request.symbols, request.expiry)
        primary = snapshots[0] if snapshots else {"symbol": request.symbols[0], "quote": {}, "option_chain": {}}
        derived = self._derive_features(primary, request.features)

        regime, confidence, regime_priority = self._classify_regime(derived)
        iv_payload = {
            "symbol": primary.get("symbol"),
            "iv_percentile": derived["iv_percentile"],
            "skew_regime": "steep" if derived["iv_percentile"] >= 0.75 else "normal",
            "volatility_context": "elevated" if derived["realized_vol"] >= 0.25 else "stable",
        }
        flow_payload = {
            "symbol": primary.get("symbol"),
            "pcr": derived["pcr"],
            "trend_strength": derived["trend_strength"],
            "flow_signal": "risk_off" if derived["pcr"] >= 1.2 else "risk_on",
        }
        regime_payload = {
            "symbol": primary.get("symbol"),
            "regime": regime,
            "confidence": confidence,
            "features": derived,
        }

        regime_event = new_event(
            source_agent=AgentName.PERCEPTION,
            target_agent="all",
            topic="market.regime",
            correlation_id=request.correlation_id,
            payload=regime_payload,
            confidence=confidence,
            priority=regime_priority,
        )
        iv_event = new_event(
            source_agent=AgentName.PERCEPTION,
            target_agent="all",
            topic="market.iv_surface",
            correlation_id=request.correlation_id,
            payload=iv_payload,
            confidence=min(confidence + 0.05, 1.0),
            priority=Priority.NORMAL,
        )
        flow_event = new_event(
            source_agent=AgentName.PERCEPTION,
            target_agent="all",
            topic="market.flow",
            correlation_id=request.correlation_id,
            payload=flow_payload,
            confidence=max(confidence - 0.05, 0.0),
            priority=Priority.NORMAL,
        )

        await self._bus.publish(regime_event.topic, regime_event)
        await self._bus.publish(iv_event.topic, iv_event)
        await self._bus.publish(flow_event.topic, flow_event)

        symbol = str(primary.get("symbol", request.symbols[0]))
        await self._memory_store.add(
            MemoryRecordInput(
                namespace=f"mem/perception/{symbol}",
                content=f"Regime={regime}; confidence={confidence}; features={derived}",
                metadata=MemoryMetadata(
                    agent=AgentName.PERCEPTION.value,
                    symbol=symbol,
                    strategy="regime-detection",
                    timeframe=request.timeframe,
                    confidence=confidence,
                    ttl=3600,
                ),
            )
        )
        await self._memory_store.add(
            MemoryRecordInput(
                namespace=f"mem/shared/{symbol}-regime",
                content=f"{symbol} regime {regime} ({confidence:.2f})",
                metadata=MemoryMetadata(
                    agent=AgentName.PERCEPTION.value,
                    symbol=symbol,
                    strategy="shared-market-context",
                    timeframe=request.timeframe,
                    confidence=confidence,
                    ttl=1800,
                ),
            )
        )

        return PerceptionEvaluateResponse(
            correlation_id=request.correlation_id,
            regime_event=regime_event,
            iv_event=iv_event,
            flow_event=flow_event,
        )

    @staticmethod
    def _derive_features(snapshot: dict[str, Any], explicit: dict[str, float]) -> dict[str, float]:
        option_chain = snapshot.get("option_chain", {}) if isinstance(snapshot, dict) else {}
        quote = snapshot.get("quote", {}) if isinstance(snapshot, dict) else {}

        realized_vol = float(explicit.get("realized_vol", abs(float(quote.get("change_pct", 0.0))) / 10 + 0.12))
        iv_percentile = float(explicit.get("iv_percentile", option_chain.get("iv_percentile", 0.55)))
        pcr = float(explicit.get("pcr", option_chain.get("pcr", 0.95)))
        trend_strength = float(explicit.get("trend_strength", min(1.0, abs(float(quote.get("change_pct", 0.0))) * 2)))

        return {
            "realized_vol": max(0.01, min(realized_vol, 1.0)),
            "iv_percentile": max(0.0, min(iv_percentile, 1.0)),
            "pcr": max(0.1, min(pcr, 3.0)),
            "trend_strength": max(0.0, min(trend_strength, 1.0)),
        }

    @staticmethod
    def _classify_regime(features: dict[str, float]) -> tuple[str, float, Priority]:
        rv = features["realized_vol"]
        ivp = features["iv_percentile"]
        trend = features["trend_strength"]
        pcr = features["pcr"]

        if rv >= 0.28 and ivp >= 0.70:
            regime = "high_vol_breakout"
            priority = Priority.HIGH
        elif rv <= 0.15 and 0.80 <= pcr <= 1.20:
            regime = "low_vol_range"
            priority = Priority.NORMAL
        elif trend >= 0.65:
            regime = "directional_trend"
            priority = Priority.HIGH
        else:
            regime = "transition"
            priority = Priority.CRITICAL

        confidence = min(0.95, max(0.45, 0.55 + abs(ivp - 0.5) * 0.4 + abs(trend - 0.5) * 0.3))
        return regime, confidence, priority
