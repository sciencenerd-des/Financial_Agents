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
from agents.perception.regime_classifier import RegimeClassifier
from agents.perception.iv_surface import IVSurfaceEngine
from agents.perception.flow_detector import FlowDetector
from agents.perception.alert_engine import AlertEngine


class PerceptionService:
    def __init__(self, market_data: MarketDataProvider, memory_store: MemoryStore, bus: MessageBus) -> None:
        self._market_data = market_data
        self._memory_store = memory_store
        self._bus = bus
        self._classifier = RegimeClassifier()
        self._iv_engine = IVSurfaceEngine(beta=0.5)
        self._flow_detector = FlowDetector()
        self._alert_engine = AlertEngine()
        # In a live setup we load model here: self._classifier.load_model("path.pkl")

    async def evaluate(self, request: PerceptionEvaluateRequest) -> PerceptionEvaluateResponse:
        snapshots = await self._market_data.snapshot(request.symbols, request.expiry)
        primary = snapshots[0] if snapshots else {"symbol": request.symbols[0], "quote": {}, "option_chain": {}}
        derived = self._derive_features(primary, request.features)

        regime_pred = self._classifier.predict_regime(derived)
        regime = regime_pred["regime"]
        confidence = regime_pred["probability"]
        regime_priority = Priority.CRITICAL if regime_pred["is_transition"] else Priority.NORMAL

        # ---- SABR IV Surface ------------------------------------------------
        option_chain = primary.get("option_chain", {}) if isinstance(primary, dict) else {}
        chain_strikes = option_chain.get("strikes", [])
        chain_ivs = option_chain.get("ivs", [])
        spot = float(primary.get("quote", {}).get("last_price", 0) or 0)

        if chain_strikes and chain_ivs and len(chain_strikes) >= 3 and spot > 0:
            # crude forward approximation (no risk-free rate adjustment)
            forward = spot
            tte = max(option_chain.get("time_to_expiry", 7 / 365.0), 1 / 365.0)
            self._iv_engine.calibrate(forward, chain_strikes, chain_ivs, tte)
            iv_payload = self._iv_engine.to_payload(str(primary.get("symbol")), chain_strikes, chain_ivs)
        else:
            # Fallback legacy payload when chain data is insufficient
            iv_payload = {
                "symbol": primary.get("symbol"),
                "iv_percentile": derived.get("iv_percentile_rank", 0.5),
                "skew_regime": "steep" if derived.get("iv_percentile_rank", 0.5) >= 0.75 else "normal",
                "volatility_context": "elevated" if derived.get("realized_vol_20d", 0.15) >= 0.25 else "stable",
            }
        # ---- Institutional Flow Detector ------------------------------------
        chain_call_oi = option_chain.get("call_oi", [])
        chain_put_oi = option_chain.get("put_oi", [])

        if chain_strikes and chain_call_oi and chain_put_oi and spot > 0:
            flow_signal = self._flow_detector.detect_flow_signals(
                spot=spot,
                strikes=chain_strikes,
                call_oi=chain_call_oi,
                put_oi=chain_put_oi,
            )
            flow_payload = self._flow_detector.to_payload(str(primary.get("symbol")), flow_signal)
        else:
            # Fallback legacy payload
            flow_payload = {
                "symbol": primary.get("symbol"),
                "pcr": derived.get("pcr_oi", 1.0),
                "trend_strength": derived.get("return_momentum_5d", 0.0),
                "flow_signal": "risk_off" if derived.get("pcr_oi", 1.0) >= 1.2 else "risk_on",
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

        # ---- Three-Tier Alert System ----------------------------------------
        iv_anomalies = iv_payload.get("anomalies", []) if isinstance(iv_payload, dict) else []
        alerts = self._alert_engine.classify_alerts(
            regime_pred=regime_pred,
            iv_anomalies=iv_anomalies,
            flow_signal=flow_payload if isinstance(flow_payload, dict) else None,
        )
        if alerts:
            alert_payload = AlertEngine.alerts_to_payload(alerts)
            alert_event = new_event(
                source_agent=AgentName.PERCEPTION,
                target_agent="all",
                topic="perception.alerts",
                correlation_id=request.correlation_id,
                payload=alert_payload,
                confidence=confidence,
                priority=Priority.HIGH if alert_payload.get("has_critical") else Priority.NORMAL,
            )
            await self._bus.publish(alert_event.topic, alert_event)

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
    def analyze_global_context(global_market_data: dict[str, Any]) -> dict[str, Any]:
        """Analyze global market context and its correlation with Indian markets.
        
        Args:
            global_market_data: Dictionary containing US and European market data
            
        Returns:
            Dictionary with global sentiment analysis and overnight gap assessment
        """
        us_sentiment = global_market_data.get("us", {}).get("sentiment", {})
        eu_sentiment = global_market_data.get("europe", {}).get("sentiment", {})
        
        # Extract key metrics
        vix_level = us_sentiment.get("vix_level", 20)
        us_direction = us_sentiment.get("direction", "neutral")
        us_spx_change = us_sentiment.get("spx_change_pct", 0)
        us_nasdaq_change = us_sentiment.get("nasdaq_change_pct", 0)
        tech_momentum = us_sentiment.get("tech_momentum", 0)
        
        eu_direction = eu_sentiment.get("direction", "neutral")
        eu_avg_change = eu_sentiment.get("average_change_pct", 0)
        
        # Determine global correlation signal
        bullish_signals = sum([
            1 if us_direction in ["bullish", "strong_bullish"] else 0,
            1 if eu_direction in ["bullish", "strong_bullish"] else 0,
        ])
        bearish_signals = sum([
            1 if us_direction in ["bearish", "strong_bearish"] else 0,
            1 if eu_direction in ["bearish", "strong_bearish"] else 0,
        ])
        
        # Global risk sentiment
        if bullish_signals > bearish_signals:
            global_risk_sentiment = "risk_on"
            india_corr_signal = "positive" if bullish_signals >= 2 else "moderate"
        elif bearish_signals > bullish_signals:
            global_risk_sentiment = "risk_off"
            india_corr_signal = "negative" if bearish_signals >= 2 else "moderate"
        else:
            global_risk_sentiment = "mixed"
            india_corr_signal = "neutral"
        
        # VIX-based overnight gap analysis
        if vix_level > 25:
            gap_risk = "high"
            expected_gap_range = "> 1.5%"
            gap_bias = "volatile"
        elif vix_level > 20:
            gap_risk = "elevated"
            expected_gap_range = "0.8% - 1.5%"
            gap_bias = us_direction if us_direction in ["bullish", "strong_bullish", "bearish", "strong_bearish"] else "neutral"
        elif vix_level > 15:
            gap_risk = "normal"
            expected_gap_range = "0.3% - 0.8%"
            gap_bias = "neutral"
        else:
            gap_risk = "low"
            expected_gap_range = "< 0.3%"
            gap_bias = "neutral"
        
        # Sector-specific insights for Indian markets
        sector_insights = {}
        
        # Tech correlation (IT sector)
        if abs(tech_momentum) > 0.5:
            sector_insights["it_sector"] = "outperformance_expected" if tech_momentum > 0 else "underperformance_risk"
        
        # Banking correlation (based on overall market direction)
        if us_direction in ["strong_bullish", "bullish"]:
            sector_insights["banking_sector"] = "positive_sentiment"
        elif us_direction in ["strong_bearish", "bearish"]:
            sector_insights["banking_sector"] = "caution_advised"
        
        # Currency impact
        euro_strength = eu_sentiment.get("euro_strength", "stable")
        pound_strength = eu_sentiment.get("pound_strength", "stable")
        
        currency_impact = "neutral"
        if euro_strength == "strengthening" or pound_strength == "strengthening":
            currency_impact = "positive_for_exporters"  # Stronger EUR/GBP helps European exporters
        elif euro_strength == "weakening" or pound_strength == "weakening":
            currency_impact = "negative_for_exporters"
        
        return {
            "global_risk_sentiment": global_risk_sentiment,
            "india_correlation_signal": india_corr_signal,
            "us_direction": us_direction,
            "us_spx_change_pct": us_spx_change,
            "us_nasdaq_change_pct": us_nasdaq_change,
            "us_tech_momentum": tech_momentum,
            "europe_direction": eu_direction,
            "europe_avg_change_pct": eu_avg_change,
            "vix_level": vix_level,
            "overnight_gap_risk": gap_risk,
            "expected_gap_range": expected_gap_range,
            "gap_bias": gap_bias,
            "sector_insights": sector_insights,
            "currency_impact": currency_impact,
        }

    @staticmethod
    def _derive_features(snapshot: dict[str, Any], explicit: dict[str, float]) -> dict[str, float]:
        option_chain = snapshot.get("option_chain", {}) if isinstance(snapshot, dict) else {}
        quote = snapshot.get("quote", {}) if isinstance(snapshot, dict) else {}

        # Mocks calculation of the 7 official architecture features
        change_pct = abs(float(quote.get("change_pct", 0.0))) / 100.0

        return_momentum = float(explicit.get("return_momentum_5d", change_pct))
        realized_vol = float(explicit.get("realized_vol_20d", change_pct * 10 + 0.10))
        iv_percentile = float(explicit.get("iv_percentile_rank", option_chain.get("iv_percentile", 0.55)))
        volume_ratio = float(explicit.get("volume_ratio", 1.0))
        breadth_ratio = float(explicit.get("breadth_ratio", 1.0))
        pcr = float(explicit.get("pcr_oi", option_chain.get("pcr", 0.95)))
        order_book_imbalance = float(explicit.get("order_book_imbalance", 0.0))

        return {
            "return_momentum_5d": return_momentum,
            "realized_vol_20d": realized_vol,
            "iv_percentile_rank": max(0.0, min(iv_percentile, 1.0)),
            "volume_ratio": volume_ratio,
            "breadth_ratio": breadth_ratio,
            "pcr_oi": max(0.1, min(pcr, 3.0)),
            "order_book_imbalance": order_book_imbalance,
        }

