import asyncio
import numpy as np
from shared.contracts import PerceptionEvaluateRequest
from shared.adapters.in_memory import InMemoryMemoryStore
from shared.messaging import InMemoryBus
from agents.perception.service import PerceptionService
from agents.perception.iv_surface import sabr_implied_vol

class MockMarketData:
    async def snapshot(self, symbols, expiry=None):
        F = 22000.0
        strikes = [F * (1 + d) for d in np.linspace(-0.06, 0.06, 13)]
        ivs = [sabr_implied_vol(F, k, 7/365, 0.8, 0.5, -0.25, 0.4) for k in strikes]
        # Synthetic OI data for flow detector
        call_oi = [int(25000 - i * 1500) for i in range(len(strikes))]
        put_oi = [int(5000 + i * 1500) for i in range(len(strikes))]
        return [{
            "symbol": s,
            "quote": {"change_pct": 1.5, "last_price": F},
            "option_chain": {
                "iv_percentile": 0.8,
                "pcr": 1.2,
                "strikes": strikes,
                "ivs": ivs,
                "call_oi": call_oi,
                "put_oi": put_oi,
                "time_to_expiry": 7 / 365,
            }
        } for s in symbols]

async def main():
    bus = InMemoryBus()
    market_data = MockMarketData()
    memory = InMemoryMemoryStore()

    service = PerceptionService(market_data, memory, bus)

    request = PerceptionEvaluateRequest(
        correlation_id="test-sabr",
        symbols=["NIFTY"],
        timeframe="intraday",
        features={}
    )

    print("Evaluating (with SABR IV Surface)...")
    response = await service.evaluate(request)

    print("\n--- Regime Event ---")
    print(response.regime_event.payload)

    print("\n--- IV Surface Event ---")
    iv = response.iv_event.payload
    print(iv)
    if "sabr_alpha" in iv:
        print(f"  ✅ SABR params: α={iv['sabr_alpha']:.4f}  ρ={iv['sabr_rho']:.4f}  ν={iv['sabr_nu']:.4f}")
        print(f"  ✅ Anomalies: {iv['anomaly_count']}")
    else:
        print("  ℹ️  Legacy fallback (no chain data)")

    print("\n--- Flow Event ---")
    print(response.flow_event.payload)

if __name__ == "__main__":
    asyncio.run(main())
