import pytest

from shared.crypto_risk_manager import CryptoRiskManager


@pytest.mark.asyncio
async def test_blocks_symbol_outside_universe():
    mgr = CryptoRiskManager()

    ok, reason, *_ = await mgr.validate_new_trade(
        trade_details={"symbol": "FAKEUSDT", "side": "LONG", "layer": "scalp"},
        open_positions=[],
        daily_pnl_pct=0.0,
        weekly_pnl_pct=0.0,
    )

    assert ok is False
    assert "approved universe" in reason


@pytest.mark.asyncio
async def test_daily_drawdown_stops_new_entries(monkeypatch):
    mgr = CryptoRiskManager()

    async def fake_ticker(_):
        return {"last": 50000.0, "bid": 49990.0, "ask": 50010.0, "quote_volume": 1_000_000_000.0, "spread_pct": 0.04}

    monkeypatch.setattr(mgr, "fetch_binance_ticker", fake_ticker)

    ok, reason, action, _ = await mgr.validate_new_trade(
        trade_details={"symbol": "BTCUSDT", "side": "LONG", "layer": "scalp"},
        open_positions=[],
        daily_pnl_pct=-4.2,
        weekly_pnl_pct=0.0,
    )

    assert ok is False
    assert action.allow_new_entries is False
    assert "daily drawdown throttle" in reason


@pytest.mark.asyncio
async def test_correlation_cap_blocks_overexposure(monkeypatch):
    mgr = CryptoRiskManager(correlation_cap_pct=1.0)

    async def fake_ticker(_):
        return {"last": 2500.0, "bid": 2499.0, "ask": 2501.0, "quote_volume": 1_000_000_000.0, "spread_pct": 0.08}

    monkeypatch.setattr(mgr, "fetch_binance_ticker", fake_ticker)

    open_positions = [
        {"symbol": "BTCUSDT", "side": "LONG", "risk_pct": 0.8},
    ]

    ok, reason, *_ = await mgr.validate_new_trade(
        trade_details={"symbol": "ETHUSDT", "side": "LONG", "layer": "swing"},
        open_positions=open_positions,
        daily_pnl_pct=0.0,
        weekly_pnl_pct=0.0,
    )

    assert ok is False
    assert "correlation cap" in reason.lower()
