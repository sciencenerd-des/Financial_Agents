"""
Data Ingestion Pipeline.

Normalizes market data from multiple broker adapters (Groww, Dhan, Fyers)
into a unified format consumable by the perception modules (IV surface,
flow detector, regime classifier).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class NormalizedOptionChain:
    """Unified option chain format for perception modules."""
    symbol: str
    spot: float
    expiry: str
    strikes: list[float]
    call_ivs: list[float]
    put_ivs: list[float]
    call_oi: list[float]
    put_oi: list[float]
    call_volumes: list[float]
    put_volumes: list[float]
    call_ltp: list[float]
    put_ltp: list[float]
    timestamp: str = ""


@dataclass
class NormalizedQuote:
    """Unified price quote."""
    symbol: str
    spot: float
    open: float
    high: float
    low: float
    close: float
    volume: float
    timestamp: str = ""


class DataIngestionPipeline:
    """Normalize data from various broker sources into unified formats."""

    def normalize_option_chain(
        self,
        raw_data: dict[str, Any],
        source: str = "unknown",
    ) -> NormalizedOptionChain:
        """
        Normalize an option chain from any supported broker.

        Supported sources: groww, dhan, fyers, generic
        """
        if source == "groww":
            return self._normalize_groww(raw_data)
        elif source == "dhan":
            return self._normalize_dhan(raw_data)
        elif source == "fyers":
            return self._normalize_fyers(raw_data)
        else:
            return self._normalize_generic(raw_data)

    def normalize_quote(
        self,
        raw_data: dict[str, Any],
        source: str = "unknown",
    ) -> NormalizedQuote:
        """Normalize a price quote from any source."""
        return NormalizedQuote(
            symbol=raw_data.get("symbol", raw_data.get("tradingSymbol", "")),
            spot=float(raw_data.get("ltp", raw_data.get("last_price", raw_data.get("spot", 0)))),
            open=float(raw_data.get("open", 0)),
            high=float(raw_data.get("high", 0)),
            low=float(raw_data.get("low", 0)),
            close=float(raw_data.get("close", raw_data.get("prev_close", 0))),
            volume=float(raw_data.get("volume", raw_data.get("totalTradedVolume", 0))),
            timestamp=str(raw_data.get("timestamp", "")),
        )

    def _normalize_groww(self, data: dict) -> NormalizedOptionChain:
        """Normalize Groww option chain format."""
        chain = data.get("optionChainData", data.get("data", {}))
        calls = chain.get("callOptions", chain.get("calls", []))
        puts = chain.get("putOptions", chain.get("puts", []))

        strikes, call_ivs, put_ivs = [], [], []
        call_oi, put_oi = [], []
        call_vol, put_vol = [], []
        call_ltp, put_ltp = [], []

        for c in calls:
            strikes.append(float(c.get("strikePrice", c.get("strike", 0))))
            call_ivs.append(float(c.get("impliedVolatility", c.get("iv", 0))))
            call_oi.append(float(c.get("openInterest", c.get("oi", 0))))
            call_vol.append(float(c.get("volume", c.get("tradedVolume", 0))))
            call_ltp.append(float(c.get("lastTradedPrice", c.get("ltp", 0))))

        for p in puts:
            put_ivs.append(float(p.get("impliedVolatility", p.get("iv", 0))))
            put_oi.append(float(p.get("openInterest", p.get("oi", 0))))
            put_vol.append(float(p.get("volume", p.get("tradedVolume", 0))))
            put_ltp.append(float(p.get("lastTradedPrice", p.get("ltp", 0))))

        logger.info("Normalized Groww chain: %d strikes for %s", len(strikes), data.get("symbol", "?"))

        return NormalizedOptionChain(
            symbol=data.get("symbol", ""),
            spot=float(data.get("spotPrice", data.get("spot", 0))),
            expiry=str(data.get("expiry", "")),
            strikes=strikes,
            call_ivs=call_ivs, put_ivs=put_ivs,
            call_oi=call_oi, put_oi=put_oi,
            call_volumes=call_vol, put_volumes=put_vol,
            call_ltp=call_ltp, put_ltp=put_ltp,
        )

    def _normalize_dhan(self, data: dict) -> NormalizedOptionChain:
        """Normalize Dhan option chain format."""
        records = data.get("data", [])
        strikes, call_ivs, put_ivs = [], [], []
        call_oi, put_oi = [], []
        call_vol, put_vol = [], []
        call_ltp, put_ltp = [], []

        for r in records:
            strike = float(r.get("strikePrice", 0))
            if strike not in strikes:
                strikes.append(strike)
            ce = r.get("CE", r.get("ce", {}))
            pe = r.get("PE", r.get("pe", {}))
            call_ivs.append(float(ce.get("iv", 0)))
            put_ivs.append(float(pe.get("iv", 0)))
            call_oi.append(float(ce.get("oi", 0)))
            put_oi.append(float(pe.get("oi", 0)))
            call_vol.append(float(ce.get("volume", 0)))
            put_vol.append(float(pe.get("volume", 0)))
            call_ltp.append(float(ce.get("ltp", 0)))
            put_ltp.append(float(pe.get("ltp", 0)))

        return NormalizedOptionChain(
            symbol=data.get("symbol", ""),
            spot=float(data.get("spot", 0)),
            expiry=str(data.get("expiry", "")),
            strikes=strikes,
            call_ivs=call_ivs, put_ivs=put_ivs,
            call_oi=call_oi, put_oi=put_oi,
            call_volumes=call_vol, put_volumes=put_vol,
            call_ltp=call_ltp, put_ltp=put_ltp,
        )

    def _normalize_fyers(self, data: dict) -> NormalizedOptionChain:
        """Normalize Fyers option chain format."""
        options = data.get("options", data.get("data", []))
        strikes, call_ivs, put_ivs = [], [], []
        call_oi, put_oi = [], []
        call_vol, put_vol = [], []
        call_ltp, put_ltp = [], []

        for opt in options:
            strike = float(opt.get("strike_price", opt.get("strikePrice", 0)))
            if strike not in strikes:
                strikes.append(strike)
            if opt.get("option_type", "") in ("CE", "call"):
                call_ivs.append(float(opt.get("iv", 0)))
                call_oi.append(float(opt.get("oi", opt.get("open_interest", 0))))
                call_vol.append(float(opt.get("volume", 0)))
                call_ltp.append(float(opt.get("ltp", 0)))
            else:
                put_ivs.append(float(opt.get("iv", 0)))
                put_oi.append(float(opt.get("oi", opt.get("open_interest", 0))))
                put_vol.append(float(opt.get("volume", 0)))
                put_ltp.append(float(opt.get("ltp", 0)))

        return NormalizedOptionChain(
            symbol=data.get("symbol", ""),
            spot=float(data.get("spot", data.get("ltp", 0))),
            expiry=str(data.get("expiry", "")),
            strikes=strikes,
            call_ivs=call_ivs, put_ivs=put_ivs,
            call_oi=call_oi, put_oi=put_oi,
            call_volumes=call_vol, put_volumes=put_vol,
            call_ltp=call_ltp, put_ltp=put_ltp,
        )

    def _normalize_generic(self, data: dict) -> NormalizedOptionChain:
        """Normalize a generic/standard option chain format."""
        return NormalizedOptionChain(
            symbol=data.get("symbol", ""),
            spot=float(data.get("spot", 0)),
            expiry=str(data.get("expiry", "")),
            strikes=[float(s) for s in data.get("strikes", [])],
            call_ivs=[float(v) for v in data.get("call_ivs", [])],
            put_ivs=[float(v) for v in data.get("put_ivs", [])],
            call_oi=[float(v) for v in data.get("call_oi", [])],
            put_oi=[float(v) for v in data.get("put_oi", [])],
            call_volumes=[float(v) for v in data.get("call_volumes", [])],
            put_volumes=[float(v) for v in data.get("put_volumes", [])],
            call_ltp=[float(v) for v in data.get("call_ltp", [])],
            put_ltp=[float(v) for v in data.get("put_ltp", [])],
        )
