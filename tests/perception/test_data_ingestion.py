"""Unit tests for Data Ingestion Pipeline."""
import pytest
from agents.perception.data_ingestion import DataIngestionPipeline


@pytest.fixture
def pipeline():
    return DataIngestionPipeline()


class TestGrowwNormalization:

    def test_groww_option_chain(self, pipeline):
        raw = {
            "symbol": "NIFTY",
            "spotPrice": 22000,
            "expiry": "2026-03-27",
            "optionChainData": {
                "callOptions": [
                    {"strikePrice": 21800, "impliedVolatility": 0.18, "openInterest": 5000, "volume": 100, "lastTradedPrice": 250},
                    {"strikePrice": 22000, "impliedVolatility": 0.15, "openInterest": 10000, "volume": 200, "lastTradedPrice": 150},
                ],
                "putOptions": [
                    {"impliedVolatility": 0.20, "openInterest": 6000, "volume": 80, "lastTradedPrice": 100},
                    {"impliedVolatility": 0.17, "openInterest": 12000, "volume": 150, "lastTradedPrice": 80},
                ],
            },
        }
        chain = pipeline.normalize_option_chain(raw, source="groww")
        assert chain.symbol == "NIFTY"
        assert chain.spot == 22000
        assert len(chain.strikes) == 2
        assert chain.call_ivs[0] == 0.18
        assert chain.put_oi[1] == 12000


class TestDhanNormalization:

    def test_dhan_option_chain(self, pipeline):
        raw = {
            "symbol": "BANKNIFTY",
            "spot": 46000,
            "expiry": "2026-03-20",
            "data": [
                {"strikePrice": 45800, "CE": {"iv": 0.22, "oi": 3000, "volume": 50, "ltp": 300}, "PE": {"iv": 0.25, "oi": 4000, "volume": 60, "ltp": 200}},
                {"strikePrice": 46000, "CE": {"iv": 0.20, "oi": 5000, "volume": 80, "ltp": 200}, "PE": {"iv": 0.23, "oi": 6000, "volume": 90, "ltp": 150}},
            ],
        }
        chain = pipeline.normalize_option_chain(raw, source="dhan")
        assert chain.symbol == "BANKNIFTY"
        assert len(chain.strikes) == 2
        assert chain.call_ivs[0] == 0.22
        assert chain.put_oi[1] == 6000


class TestGenericNormalization:

    def test_generic_chain(self, pipeline):
        raw = {
            "symbol": "NIFTY",
            "spot": 22000,
            "expiry": "2026-03-27",
            "strikes": [21800, 22000, 22200],
            "call_ivs": [0.18, 0.15, 0.16],
            "put_ivs": [0.20, 0.17, 0.18],
            "call_oi": [5000, 10000, 7000],
            "put_oi": [6000, 12000, 8000],
            "call_volumes": [100, 200, 150],
            "put_volumes": [80, 150, 100],
            "call_ltp": [250, 150, 80],
            "put_ltp": [100, 80, 130],
        }
        chain = pipeline.normalize_option_chain(raw, source="generic")
        assert len(chain.strikes) == 3
        assert chain.call_ltp[2] == 80


class TestQuoteNormalization:

    def test_basic_quote(self, pipeline):
        raw = {"symbol": "NIFTY", "ltp": 22050, "open": 21980, "high": 22100, "low": 21950, "close": 22000, "volume": 500000}
        q = pipeline.normalize_quote(raw)
        assert q.symbol == "NIFTY"
        assert q.spot == 22050
        assert q.volume == 500000

    def test_alternate_keys(self, pipeline):
        raw = {"tradingSymbol": "BANKNIFTY", "last_price": 46100, "prev_close": 46000, "open": 46050, "high": 46200, "low": 45900, "totalTradedVolume": 300000}
        q = pipeline.normalize_quote(raw)
        assert q.symbol == "BANKNIFTY"
        assert q.spot == 46100
