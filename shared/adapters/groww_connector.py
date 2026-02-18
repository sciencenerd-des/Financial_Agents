from __future__ import annotations

import asyncio
import re
import time
from typing import Any

from shared.adapters.base import MarketDataProvider
from shared.errors import ProviderError, ProviderTimeoutError

# Symbol validation pattern
SYMBOL_PATTERN = re.compile(r'^[A-Z0-9]+(?:[0-9]{2}[A-Z]{3}(?:FUT|CE|PE))?$')

def validate_symbol(symbol: str) -> bool:
    """Validate symbol format to prevent injection attacks."""
    if not symbol or len(symbol) > 50:
        return False
    return bool(SYMBOL_PATTERN.match(symbol.upper()))


class GrowwConnector(MarketDataProvider):
    """Official Groww Trade API connector using the growwapi Python SDK."""

    _INDEX_UNDERLYINGS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "SENSEX", "MIDCPNIFTY"}

    def __init__(
        self,
        api_key: str,
        access_token: str = "",
        api_secret: str = "",
        totp: str = "",
        timeout_seconds: int = 20,
        max_retries: int = 2,
        groww_api: Any | None = None,
        groww_feed: Any | None = None,
    ) -> None:
        self._api_key = api_key
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._instrument_cache: dict[str, tuple[dict[str, Any], float]] = {}  # (data, timestamp)
        self._cache_ttl_seconds = 3600  # 1 hour
        self._max_cache_size = 1000
        self._thread_limiter = asyncio.Semaphore(10)  # Limit concurrent threads

        if groww_api is not None:
            self._groww = groww_api
        else:
            self._groww = self._build_client(
                api_key=api_key,
                access_token=access_token,
                api_secret=api_secret,
                totp=totp,
            )

        self._feed = groww_feed

    async def fetch_quote(self, symbol: str) -> dict[str, Any]:
        # Validate symbol format
        if not validate_symbol(symbol):
            raise ProviderError(f"Invalid symbol format: {symbol}")
            
        if self._looks_derivative_symbol(symbol):
            segment_candidates = [self._groww.SEGMENT_FNO]
            exchange_candidates = [self._groww.EXCHANGE_NSE]
            exchange_bse = getattr(self._groww, "EXCHANGE_BSE", None)
            if exchange_bse and exchange_bse not in exchange_candidates:
                exchange_candidates.append(exchange_bse)
        else:
            instrument = await self._get_instrument(symbol)
            segment_primary = str(instrument.get("segment") or self._default_segment(symbol)).upper()
            exchange_primary = str(instrument.get("exchange") or self._groww.EXCHANGE_NSE).upper()
            segment_candidates = [segment_primary]
            if segment_primary != self._groww.SEGMENT_FNO:
                segment_candidates.append(self._groww.SEGMENT_FNO)
            exchange_candidates = [exchange_primary]
            exchange_bse = getattr(self._groww, "EXCHANGE_BSE", None)
            if exchange_bse and exchange_bse not in exchange_candidates:
                exchange_candidates.append(exchange_bse)

        last_error: Exception | None = None
        for exchange in exchange_candidates:
            for segment in segment_candidates:
                try:
                    quote = await self._call_with_retry(
                        self._groww.get_quote,
                        trading_symbol=symbol,
                        exchange=exchange,
                        segment=segment,
                        timeout=self._timeout_seconds,
                    )
                    return quote if isinstance(quote, dict) else {"data": quote}
                except ProviderError as exc:
                    last_error = exc
                    continue

        raise ProviderError(f"Groww quote lookup failed for {symbol}: {last_error}")

    async def fetch_option_chain(self, underlying: str, expiry: str | None = None) -> dict[str, Any]:
        # Validate underlying symbol
        if not validate_symbol(underlying):
            raise ProviderError(f"Invalid underlying symbol format: {underlying}")
            
        if not expiry:
            return {}

        option_chain = await self._call_with_retry(
            self._groww.get_option_chain,
            exchange=self._groww.EXCHANGE_NSE,
            underlying=underlying,
            expiry_date=expiry,
            timeout=self._timeout_seconds,
        )
        return option_chain if isinstance(option_chain, dict) else {"data": option_chain}

    async def snapshot(self, symbols: list[str], expiry: str | None = None) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for symbol in symbols:
            quote, option_chain = await asyncio.gather(
                self.fetch_quote(symbol),
                self.fetch_option_chain(symbol, expiry),
            )
            output.append(
                {
                    "symbol": symbol,
                    "timestamp": int(time.time()),
                    "quote": quote,
                    "option_chain": option_chain,
                }
            )
        return output

    async def stream(self, symbols: list[str], poll_interval_seconds: int = 3, max_iterations: int | None = None, stop_event: asyncio.Event | None = None):
        # GrowwFeed requires exchange token instrumentation; fallback to snapshot polling if unavailable.
        feed_instruments = await self._build_feed_instruments(symbols)
        iteration = 0
        if not feed_instruments:
            while True:
                if stop_event and stop_event.is_set():
                    break
                if max_iterations is not None and iteration >= max_iterations:
                    break
                yield await self.snapshot(symbols)
                iteration += 1
                await asyncio.sleep(poll_interval_seconds)
            return

        feed = self._ensure_feed()
        await self._call_with_retry(feed.subscribe_ltp, instrument_list=feed_instruments)

        while True:
            if stop_event and stop_event.is_set():
                break
            if max_iterations is not None and iteration >= max_iterations:
                break
            ltp_payload = await self._call_with_retry(feed.get_ltp)
            yield {
                "timestamp": int(time.time()),
                "symbols": symbols,
                "ltp": ltp_payload,
            }
            iteration += 1
            await asyncio.sleep(poll_interval_seconds)

    def _build_client(self, *, api_key: str, access_token: str, api_secret: str, totp: str):
        try:
            from growwapi import GrowwAPI
        except Exception as exc:
            raise ProviderError("growwapi package is not installed") from exc

        token = access_token.strip()
        if not token:
            secret = api_secret.strip() or None
            otp = totp.strip() or None
            if not secret and not otp:
                raise ProviderError(
                    "Groww auth missing: provide GROWW_ACCESS_TOKEN or GROWW_API_SECRET/GROWW_TOTP with GROWW_API_KEY"
                )
            try:
                token_value = GrowwAPI.get_access_token(api_key=api_key, secret=secret, totp=otp)
            except Exception as exc:
                raise ProviderError(f"Groww token generation failed: {exc}") from exc
            token = self._extract_token(token_value)

        try:
            return GrowwAPI(token)
        except Exception as exc:
            raise ProviderError(f"Groww client initialization failed: {exc}") from exc

    @staticmethod
    def _extract_token(token_value: Any) -> str:
        if isinstance(token_value, str):
            return token_value
        if isinstance(token_value, dict):
            for key in ("token", "access_token", "jwt"):
                value = token_value.get(key)
                if value:
                    return str(value)
        raise ProviderError(f"Unsupported Groww token payload: {token_value}")

    def _ensure_feed(self):
        if self._feed is not None:
            return self._feed
        try:
            from growwapi import GrowwFeed

            self._feed = GrowwFeed(self._groww)
            return self._feed
        except Exception as exc:
            raise ProviderError(f"Groww feed initialization failed: {exc}") from exc

    async def _build_feed_instruments(self, symbols: list[str]) -> list[dict[str, str]]:
        instruments: list[dict[str, str]] = []
        for symbol in symbols:
            instrument = await self._get_instrument(symbol)
            exchange_token = self._extract_exchange_token(instrument)
            if not exchange_token:
                continue
            instruments.append(
                {
                    "exchange": str(instrument.get("exchange") or self._groww.EXCHANGE_NSE).upper(),
                    "segment": str(instrument.get("segment") or self._default_segment(symbol)).upper(),
                    "exchange_token": str(exchange_token),
                }
            )
        return instruments

    async def _get_instrument(self, symbol: str) -> dict[str, Any]:
        normalized = symbol.upper()
        cached = self._instrument_cache.get(normalized)
        
        # Check cache with TTL
        if cached:
            data, timestamp = cached
            if time.time() - timestamp < self._cache_ttl_seconds:
                return data
        
        # Evict oldest if at capacity
        if len(self._instrument_cache) >= self._max_cache_size:
            oldest = min(self._instrument_cache.items(), key=lambda x: x[1][1])
            del self._instrument_cache[oldest[0]]
        
        try:
            instrument = await self._call_with_retry(
                self._groww.get_instrument_by_exchange_and_trading_symbol,
                exchange=self._groww.EXCHANGE_NSE,
                trading_symbol=normalized,
            )
            if not isinstance(instrument, dict):
                instrument = {}
        except ProviderError:
            instrument = {}

        if "segment" not in instrument:
            instrument["segment"] = self._default_segment(normalized)
        if "exchange" not in instrument:
            instrument["exchange"] = self._groww.EXCHANGE_NSE

        # Cache with timestamp
        self._instrument_cache[normalized] = (instrument, time.time())
        return instrument

    def _default_segment(self, symbol: str) -> str:
        return self._groww.SEGMENT_FNO if symbol.upper() in self._INDEX_UNDERLYINGS else self._groww.SEGMENT_CASH

    @staticmethod
    def _extract_exchange_token(instrument: dict[str, Any]) -> str | None:
        for key in ("exchange_token", "exchangeToken", "instrument_token", "exchangeTokenId"):
            token = instrument.get(key)
            if token:
                return str(token)
        return None

    @staticmethod
    def _looks_derivative_symbol(symbol: str) -> bool:
        upper = symbol.upper()
        return bool(re.search(r"(CE|PE|FUT)$", upper)) or bool(re.search(r"[0-9]{5,}", upper))

    async def _call_with_retry(self, fn, **kwargs):
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                # Use semaphore to prevent thread explosion
                async with self._thread_limiter:
                    return await asyncio.wait_for(
                        asyncio.to_thread(fn, **kwargs),
                        timeout=self._timeout_seconds
                    )
            except asyncio.TimeoutError:
                last_error = ProviderTimeoutError(f"Groww SDK call timed out after {self._timeout_seconds}s")
                if attempt >= self._max_retries:
                    break
                await asyncio.sleep(min(2**attempt, 3))
            except Exception as exc:
                last_error = exc
                error_text = str(exc).lower()
                # Parameter/segment errors are deterministic; retries only add latency.
                if any(token in error_text for token in ("bad request", "wrong segment", "invalid")):
                    break
                if attempt >= self._max_retries:
                    break
                await asyncio.sleep(min(2**attempt, 3))

        if last_error and "Authentication failed" in str(last_error):
            raise ProviderError(
                "Groww authentication failed. Refresh GROWW_ACCESS_TOKEN or configure GROWW_API_SECRET/GROWW_TOTP so token can be generated via GrowwAPI.get_access_token()."
            )
        raise ProviderError(f"Groww SDK call failed: {last_error}")
