"""
End-to-End Pipeline Test.

Exercises the full 5-agent flow:
  Market data → Perception → Drafting → Verification → Orchestrator → Translation
All using in-memory bus and mocked adapters.
"""
import pytest

from agents.perception.regime_classifier import RegimeClassifier
from agents.perception.iv_surface import IVSurfaceEngine
from agents.perception.flow_detector import FlowDetector
from agents.perception.alert_engine import AlertEngine
from agents.drafting.strategy_selector import StrategySelector
from agents.drafting.strike_selector import StrikeSelector
from agents.drafting.position_sizer import PositionSizer
from agents.verification.pricer import OptionPricer
from agents.verification.audit_pipeline import AuditPipeline
from agents.verification.stress_tester import StressTester
from agents.verification.attribution import PnLAttribution
from agents.orchestrator.portfolio_state import PortfolioStateManager
from agents.orchestrator.invariant_checker import InvariantChecker
from agents.orchestrator.adjustment_protocol import AdjustmentProtocol
from agents.orchestrator.event_router import EventRouter
from agents.translation.regulatory_monitor import RegulatoryMonitor
from agents.translation.narrative_generator import NarrativeGenerator
from agents.translation.delivery_router import DeliveryRouter


class TestE2EPipeline:
    """Full pipeline exercising all 5 agents in sequence."""

    def test_full_pipeline(self):
        """Market data → Perception → Drafting → Verification → Orchestrator → Translation."""

        # ---- 1. PERCEPTION: process market data ----
        iv_engine = IVSurfaceEngine()
        flow_detector = FlowDetector()
        alert_engine = AlertEngine()

        # Simulate market data
        strikes = [21800, 21900, 22000, 22100, 22200]
        call_ivs = [0.18, 0.17, 0.155, 0.16, 0.17]
        call_oi = [5000, 10000, 20000, 15000, 8000]
        put_oi = [8000, 12000, 18000, 14000, 6000]
        spot = 22000.0

        # IV Surface
        iv_engine.calibrate(spot, strikes, call_ivs, time_to_expiry=7/365)
        iv_payload = iv_engine.to_payload("NIFTY", strikes, call_ivs)
        assert "params" in iv_payload or "symbol" in iv_payload  # payload was generated

        # Flow
        flow = flow_detector.detect_flow_signals(spot, strikes, call_oi, put_oi)
        assert flow.max_pain > 0

        # Alerts
        regime_pred = {"regime": "Bull_Trending", "probability": 0.75, "is_transition": True}
        flow_dict = {"bias": flow.bias, "strength": flow.strength, "max_pain": flow.max_pain, "pcr_overall": flow.pcr.overall_pcr}
        alerts = alert_engine.classify_alerts(regime_pred=regime_pred, flow_signal=flow_dict)
        assert len(alerts) >= 1

        # ---- 2. DRAFTING: create trade plan ----
        selector = StrategySelector()
        rec = selector.select(bias="bullish", regime="Bull_Trending", horizon="swing")
        assert rec.strategy == "bull_call_spread"

        strike_sel = StrikeSelector()
        spread = strike_sel.select_spread_strikes(
            spot=spot, strikes=strikes, ivs=call_ivs, oi=call_oi, is_call=True,
        )
        assert "long" in spread and "short" in spread

        sizer = PositionSizer()
        sizing = sizer.calculate_size(capital=1_000_000, risk_per_lot=5000)
        assert sizing.lots > 0

        plan = {
            "strategy": rec.strategy,
            "bias": "bullish",
            "risk_budget": 10000,
            "max_loss": 5000,
            "expected_return": 8000,
            "legs": [
                {"action": "buy", "instrument": "call", "strike": spread["long"].strike, "quantity": sizing.lots * 50, "delta": 0.35},
                {"action": "sell", "instrument": "call", "strike": spread["short"].strike, "quantity": sizing.lots * 50, "delta": -0.20},
            ],
        }

        # ---- 3. VERIFICATION: audit trade plan ----
        pricer = OptionPricer()
        bs = pricer.black_scholes(spot, spread["long"].strike, 7/365, 0.07, 0.155, "call")
        assert bs.price > 0

        pipeline = AuditPipeline()
        audit = pipeline.run_audit(plan)
        assert audit.overall_score > 0
        assert len(audit.dimensions) == 7

        tester = StressTester()
        stress = tester.run_scenarios(plan["legs"], spot=spot, iv=0.155, tte=7/365, max_loss=5000)
        assert len(stress.scenarios) == 7

        # ---- 4. ORCHESTRATOR: portfolio management ----
        mgr = PortfolioStateManager(capital=1_000_000)
        mgr.add_position("plan-001", "NIFTY", plan["legs"], spot=spot, iv=0.155)
        snap = mgr.snapshot()
        assert snap.position_count == 1
        assert snap.total_market_value > 0  # position has value

        checker = InvariantChecker(max_concentration_pct=100)  # single position = 100% concentration
        inv_result = checker.check({
            "net_delta": snap.net_delta,
            "net_vega": snap.net_vega,
            "margin_utilization": snap.margin_utilization,
            "concentration": snap.concentration,
            "daily_pnl": 0,
        })
        assert inv_result.passed is True  # clean portfolio with relaxed concentration

        # Test regime transition
        protocol = AdjustmentProtocol()
        adj = protocol.generate_adjustments(
            "Range_Quiet", "Bull_Trending",
            {"plan-001": {"strategy": "bull_call_spread", "symbol": "NIFTY"}},
        )
        assert adj.phase3_count >= 1  # always has redeployment

        # ---- 5. TRANSLATION: generate reports ----
        narrator = NarrativeGenerator()
        narrative = narrator.generate({
            "symbol": "NIFTY",
            "strategy": rec.strategy,
            "bias": "bullish",
            "regime": "Bull_Trending",
            "confidence": 0.72,
            "max_loss": 5000,
            "expected_return": 8000,
            "net_delta": snap.net_delta,
            "net_vega": snap.net_vega,
            "margin_utilization": snap.margin_utilization,
            "daily_pnl": 0,
            "positions_count": 1,
        }, audience="trader")
        assert "Bull Call Spread" in narrative.title

        router = DeliveryRouter()
        delivery = router.route(
            {"title": narrative.title, "summary": narrative.summary, "body": narrative.body, "actions": narrative.actions},
            priority="high", audience="trader",
        )
        assert delivery.channel_count >= 2

        # ---- P&L Attribution ----
        attr = PnLAttribution()
        pnl = attr.decompose(plan["legs"], 22000, 22100, 0.155, 0.155, 7/365, 5/365)
        components = pnl.delta_pnl + pnl.gamma_pnl + pnl.theta_pnl + pnl.vega_pnl + pnl.residual_pnl
        assert abs(pnl.total_pnl - components) < 0.1

    @pytest.mark.asyncio
    async def test_event_router_pipeline(self):
        """Test the EventRouter wiring across agents."""
        router = EventRouter()
        pipeline_trace = []

        async def on_alert(event):
            pipeline_trace.append("alert_received")
            return {"action": "draft_plan"}

        async def on_plan(event):
            pipeline_trace.append("plan_audited")
            return {"decision": "pass"}

        async def on_audit(event):
            pipeline_trace.append("audit_processed")
            return {"approved": True}

        router.setup_default_routes(
            on_alert=on_alert,
            on_trade_plan=on_plan,
            on_audit_result=on_audit,
        )

        # Simulate the pipeline flow
        await router.route_event("perception.alerts", {"type": "tier1", "regime": "Bull_Trending"})
        await router.route_event("trade.plan", {"plan_id": "p1", "strategy": "bull_call_spread"})
        await router.route_event("trade.audit", {"plan_id": "p1", "decision": "pass"})

        assert pipeline_trace == ["alert_received", "plan_audited", "audit_processed"]
        assert len(router.route_log) == 3
