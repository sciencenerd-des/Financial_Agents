from __future__ import annotations

import pytest

from shared.option_tradability import run_contract_tradability_pass


class FakeProvider:
    async def fetch_option_chain(self, underlying: str, expiry: str):
        return {
            "underlying_ltp": 25000,
            "strikes": {
                "24900": {
                    "CE": {"trading_symbol": "NIFTY24900CE", "volume": 10000, "open_interest": 90000},
                    "PE": {"trading_symbol": "NIFTY24900PE", "volume": 8000, "open_interest": 95000},
                },
                "25000": {
                    "CE": {"trading_symbol": "NIFTY25000CE", "volume": 25000, "open_interest": 130000},
                    "PE": {"trading_symbol": "NIFTY25000PE", "volume": 21000, "open_interest": 120000},
                },
                "25100": {
                    "CE": {"trading_symbol": "NIFTY25100CE", "volume": 9000, "open_interest": 70000},
                    "PE": {"trading_symbol": "NIFTY25100PE", "volume": 11000, "open_interest": 88000},
                },
            },
        }

    async def fetch_quote(self, symbol: str):
        quotes = {
            "NIFTY24900CE": {"bid_price": 100, "offer_price": 100.2, "volume": 10000, "open_interest": 90000},
            "NIFTY24900PE": {"bid_price": 98, "offer_price": 99.4, "volume": 8000, "open_interest": 95000},
            "NIFTY25000CE": {"bid_price": 150, "offer_price": 150.25, "volume": 25000, "open_interest": 130000},
            "NIFTY25000PE": {"bid_price": 148, "offer_price": 148.24, "volume": 21000, "open_interest": 120000},
            "NIFTY25100CE": {"bid_price": 105, "offer_price": 106.5, "volume": 9000, "open_interest": 70000},
            "NIFTY25100PE": {"bid_price": 104, "offer_price": 104.2, "volume": 11000, "open_interest": 88000},
        }
        return quotes[symbol]


@pytest.mark.asyncio
async def test_tradability_shortlists_top_contracts() -> None:
    result = await run_contract_tradability_pass(
        FakeProvider(),
        underlying="NIFTY",
        expiry="2026-02-19",
        spread_threshold_pct=0.30,
        strike_window=2,
    )

    assert result["status"] == "OK"
    assert len(result["shortlist"]) == 3
    assert result["shortlist"][0]["metrics"]["spread_pct"] <= 0.30
    assert any("spread_pct" in reason for reason in result["shortlist"][0]["reasons"])
    assert len(result["rejects"]) >= 1


class EmptyChainProvider:
    async def fetch_option_chain(self, underlying: str, expiry: str):
        return {"underlying_ltp": 0, "strikes": {}}

    async def fetch_quote(self, symbol: str):
        return {}


@pytest.mark.asyncio
async def test_tradability_handles_empty_chain() -> None:
    result = await run_contract_tradability_pass(
        EmptyChainProvider(),
        underlying="NIFTY",
        expiry="2026-02-19",
    )
    assert result["status"] == "INSUFFICIENT_DATA"
    assert "option_chain.strikes" in result["missing_fields"]
