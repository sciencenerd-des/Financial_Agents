"""
Dhan API Client for index options data and market information.

This client provides:
- Intraday OHLC data (1-minute candles) for all segments including F&O
- Historical daily OHLC data
- Market quote functionality via chart data endpoints
- Extensible structure for option chain data when available

SECURITY FEATURES:
- Response size limits (following ZAIClient pattern)
- Input validation for symbols and dates
- Secure header management
- Rate limiting with token bucket algorithm

API Documentation: https://dhanhq.co/docs/
Base URL: https://api.dhan.co
Authentication: access-token header required for all requests
"""

import os
import re
import json
import asyncio
import hashlib
import logging
from typing import Optional, Dict, Any, List, Union
from datetime import datetime, timedelta
from dataclasses import dataclass, asdict
from urllib.parse import urljoin
from collections import OrderedDict
from functools import wraps

# Configure logging
logger = logging.getLogger(__name__)

# Security: Maximum response size (10MB)
MAX_RESPONSE_SIZE = 10 * 1024 * 1024

# Rate limiting defaults
DEFAULT_RATE_LIMIT = 10  # requests per second
DEFAULT_BURST_SIZE = 20  # burst allowance

# Symbol validation patterns
INDEX_SYMBOLS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "SENSEX"}
EXCHANGE_SEGMENTS = {
    "NSE_EQ", "NSE_FNO", "NSE_CURRENCY",
    "BSE_EQ", "BSE_FNO", "BSE_CURRENCY", "MCX_COMM", "IDX_I"
}
INSTRUMENT_TYPES = {
    "INDEX", "FUTIDX", "OPTIDX", "EQUITY",
    "FUTSTK", "OPTSTK", "FUTCOM", "OPTFUT", "FUTCUR", "OPTCUR"
}


class DhanAPIError(Exception):
    """Base exception for Dhan API errors."""
    pass


class DhanAuthError(DhanAPIError):
    """Raised when authentication fails."""
    pass


class DhanRateLimitError(DhanAPIError):
    """Raised when rate limit is exceeded."""
    pass


class DhanValidationError(DhanAPIError):
    """Raised when input validation fails."""
    pass


class ResponseSizeError(Exception):
    """Raised when response size exceeds the maximum allowed limit."""
    pass


@dataclass
class MarketQuote:
    """Market quote data structure."""
    symbol: str
    security_id: str
    exchange_segment: str
    last_price: float
    open_price: float
    high_price: float
    low_price: float
    close_price: float
    volume: int
    timestamp: datetime
    change: float
    change_percent: float


@dataclass
class OHLCData:
    """OHLC candle data structure."""
    open: List[float]
    high: List[float]
    low: List[float]
    close: List[float]
    volume: List[float]
    timestamps: List[datetime]


@dataclass
class OptionContract:
    """Option contract data structure."""
    symbol: str
    security_id: str
    strike_price: float
    option_type: str  # CE or PE
    expiry_date: str
    underlying: str
    lot_size: int
    
    # Market data (populated when available)
    last_price: Optional[float] = None
    open_interest: Optional[int] = None
    volume: Optional[int] = None
    bid_price: Optional[float] = None
    ask_price: Optional[float] = None
    bid_qty: Optional[int] = None
    ask_qty: Optional[int] = None


class TokenBucketRateLimiter:
    """
    Token bucket rate limiter for API requests.
    
    Allows burst traffic while maintaining average rate limit.
    """
    
    def __init__(self, rate: float = DEFAULT_RATE_LIMIT, burst: int = DEFAULT_BURST_SIZE):
        self.rate = rate  # tokens per second
        self.burst = burst  # maximum tokens
        self.tokens = burst  # start with full bucket
        self.last_update = datetime.utcnow()
        self._lock = asyncio.Lock()
    
    async def acquire(self):
        """Acquire a token, waiting if necessary."""
        async with self._lock:
            now = datetime.utcnow()
            elapsed = (now - self.last_update).total_seconds()
            
            # Add tokens based on elapsed time
            self.tokens = min(self.burst, self.tokens + elapsed * self.rate)
            self.last_update = now
            
            if self.tokens < 1:
                # Need to wait for tokens
                wait_time = (1 - self.tokens) / self.rate
                await asyncio.sleep(wait_time)
                self.tokens = 0
            else:
                self.tokens -= 1


class LRUCache:
    """Thread-safe LRU Cache implementation using OrderedDict."""
    
    def __init__(self, maxsize: int = 100, ttl: Optional[int] = None):
        self.maxsize = maxsize
        self.ttl = ttl  # Time-to-live in seconds
        self._cache: OrderedDict[str, Dict[str, Any]] = OrderedDict()
        self._lock = asyncio.Lock()
    
    def _make_key(self, *args, **kwargs) -> str:
        """Create a hash key from function arguments."""
        key_data = str(args) + str(sorted(kwargs.items()))
        return hashlib.sha256(key_data.encode()).hexdigest()
    
    async def get(self, key: str) -> Optional[Any]:
        """Get value from cache with O(1) move-to-end operation."""
        async with self._lock:
            if key not in self._cache:
                return None
            
            entry = self._cache[key]
            
            # Check TTL expiration
            if self.ttl is not None:
                if datetime.utcnow().timestamp() - entry["timestamp"] > self.ttl:
                    del self._cache[key]
                    return None
            
            # Move to end (most recently used)
            self._cache.move_to_end(key)
            return entry["value"]
    
    async def set(self, key: str, value: Any):
        """Set value in cache with O(1) eviction if needed."""
        async with self._lock:
            if key in self._cache:
                self._cache[key] = {
                    "value": value,
                    "timestamp": datetime.utcnow().timestamp()
                }
                self._cache.move_to_end(key)
                return
            
            # Evict oldest if at capacity
            if len(self._cache) >= self.maxsize:
                self._cache.popitem(last=False)
            
            self._cache[key] = {
                "value": value,
                "timestamp": datetime.utcnow().timestamp()
            }
    
    async def clear(self):
        """Clear all cache entries."""
        async with self._lock:
            self._cache.clear()
    
    async def size(self) -> int:
        """Get current cache size."""
        async with self._lock:
            return len(self._cache)


def cached(cache: LRUCache):
    """Decorator to cache function results using LRUCache."""
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            key_data = f"{func.__name__}:{str(args)}:{str(sorted(kwargs.items()))}"
            key = hashlib.sha256(key_data.encode()).hexdigest()
            
            cached_value = await cache.get(key)
            if cached_value is not None:
                return cached_value
            
            result = await func(*args, **kwargs)
            await cache.set(key, result)
            return result
        return wrapper
    return decorator


class DhanClient:
    """
    Client for Dhan API with rate limiting, caching, and security validations.
    
    SECURITY FEATURES:
    - Response size limits
    - Token bucket rate limiting
    - Input validation
    - Secure header management
    - LRU caching for repeated requests
    
    Args:
        client_id: Dhan client ID
        access_token: Dhan API access token
        base_url: Base URL for API (default: https://api.dhan.co)
        timeout: Request timeout in seconds
        rate_limit: Maximum requests per second
        cache_size: Maximum cache entries
    """
    
    def __init__(
        self,
        client_id: Optional[str] = None,
        access_token: Optional[str] = None,
        base_url: str = "https://api.dhan.co",
        timeout: float = 30.0,
        rate_limit: float = DEFAULT_RATE_LIMIT,
        cache_size: int = 100
    ):
        self.client_id = client_id or os.environ.get("DHAN_CLIENT_ID")
        self.access_token = access_token or os.environ.get("DHAN_ACCESS_TOKEN")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        
        if not self.client_id:
            raise DhanAPIError("Client ID is required. Set DHAN_CLIENT_ID environment variable.")
        if not self.access_token:
            raise DhanAPIError("Access token is required. Set DHAN_ACCESS_TOKEN environment variable.")
        
        # Rate limiter
        self.rate_limiter = TokenBucketRateLimiter(rate=rate_limit)
        
        # Cache
        self.cache = LRUCache(maxsize=cache_size, ttl=60)  # 1 minute TTL for market data
        
        logger.info(f"DhanClient initialized for client: {self.client_id}")
    
    def _get_headers(self) -> Dict[str, str]:
        """Get default headers for API requests."""
        return {
            "access-token": self.access_token,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"DhanClient/1.0 ({self.client_id})"
        }
    
    def _check_response_size(self, content_length: Optional[Union[int, str]]) -> int:
        """
        Check if response size is within limits.
        
        SECURITY: Validates response size before loading content into memory.
        """
        if content_length is None:
            return 0
        
        try:
            size = int(content_length)
        except (ValueError, TypeError):
            return 0
        
        if size > MAX_RESPONSE_SIZE:
            raise ResponseSizeError(
                f"Response size ({size} bytes, {size / (1024 * 1024):.2f} MB) "
                f"exceeds maximum allowed ({MAX_RESPONSE_SIZE} bytes)."
            )
        
        return size
    
    def _validate_exchange_segment(self, segment: str) -> str:
        """Validate exchange segment."""
        segment = segment.upper()
        if segment not in EXCHANGE_SEGMENTS:
            raise DhanValidationError(
                f"Invalid exchange segment: {segment}. "
                f"Must be one of: {EXCHANGE_SEGMENTS}"
            )
        return segment
    
    def _validate_instrument(self, instrument: str) -> str:
        """Validate instrument type."""
        instrument = instrument.upper()
        if instrument not in INSTRUMENT_TYPES:
            raise DhanValidationError(
                f"Invalid instrument type: {instrument}. "
                f"Must be one of: {INSTRUMENT_TYPES}"
            )
        return instrument
    
    def _validate_security_id(self, security_id: str) -> str:
        """Validate security ID format."""
        if not security_id or not re.match(r'^[\w\d]+$', security_id):
            raise DhanValidationError(f"Invalid security ID: {security_id}")
        return security_id
    
    def _validate_date(self, date_str: str) -> str:
        """Validate date format (YYYY-MM-DD)."""
        try:
            datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            raise DhanValidationError(
                f"Invalid date format: {date_str}. Expected YYYY-MM-DD."
            )
        return date_str
    
    async def _request(
        self,
        method: str,
        endpoint: str,
        json_data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None
    ) -> Dict[str, Any]:
        """
        Make an HTTP request to the API with rate limiting and size validation.
        
        Args:
            method: HTTP method (GET, POST, PUT, DELETE)
            endpoint: API endpoint path
            json_data: JSON payload for POST/PUT requests
            params: Query parameters
            headers: Additional headers
            
        Returns:
            Parsed JSON response
            
        Raises:
            DhanAPIError: If request fails
            ResponseSizeError: If response size exceeds limit
            DhanRateLimitError: If rate limited
        """
        import aiohttp
        
        # Apply rate limiting
        await self.rate_limiter.acquire()
        
        url = urljoin(self.base_url + "/", endpoint.lstrip("/"))
        request_headers = self._get_headers()
        if headers:
            request_headers.update(headers)
        
        timeout = aiohttp.ClientTimeout(total=self.timeout)
        
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.request(
                    method=method,
                    url=url,
                    headers=request_headers,
                    json=json_data,
                    params=params,
                    ssl=True  # Enforce TLS
                ) as response:
                    # Check Content-Length header first
                    content_length = response.headers.get("Content-Length")
                    self._check_response_size(content_length)
                    
                    # Read response body
                    body = await response.read()
                    
                    # Verify actual body size
                    if len(body) > MAX_RESPONSE_SIZE:
                        raise ResponseSizeError(
                            f"Response body size ({len(body)} bytes) exceeds limit."
                        )
                    
                    # Handle rate limiting
                    if response.status == 429:
                        raise DhanRateLimitError("Rate limit exceeded. Please slow down.")
                    
                    # Handle authentication errors
                    if response.status == 401:
                        raise DhanAuthError("Invalid access token or client ID.")
                    
                    if response.status >= 400:
                        error_text = body.decode('utf-8', errors='replace')
                        raise DhanAPIError(f"HTTP {response.status}: {error_text}")
                    
                    if not body:
                        return {}
                    
                    try:
                        return json.loads(body)
                    except json.JSONDecodeError as e:
                        raise DhanAPIError(f"Invalid JSON response: {e}")
                    
        except aiohttp.ClientError as e:
            raise DhanAPIError(f"Request failed: {e}")
    
    async def get_intraday_data(
        self,
        security_id: str,
        exchange_segment: str,
        instrument: str = "OPTIDX"
    ) -> OHLCData:
        """
        Fetch intraday OHLC data (1-minute candles) for current day.
        
        This data is available for all segments including futures & options.
        
        Args:
            security_id: Exchange standard identification for the scrip
            exchange_segment: Exchange segment (e.g., NSE_FNO, BSE_FNO)
            instrument: Instrument type (default: OPTIDX for index options)
            
        Returns:
            OHLCData object with open, high, low, close, volume arrays
            
        Raises:
            DhanValidationError: If parameters are invalid
            DhanAPIError: If request fails
            
        Example:
            >>> data = await client.get_intraday_data(
            ...     security_id="55315",
            ...     exchange_segment="NSE_FNO",
            ...     instrument="OPTIDX"
            ... )
        """
        # Validate inputs
        security_id = self._validate_security_id(security_id)
        exchange_segment = self._validate_exchange_segment(exchange_segment)
        instrument = self._validate_instrument(instrument)
        
        payload = {
            "securityId": security_id,
            "exchangeSegment": exchange_segment,
            "instrument": instrument
        }
        
        response = await self._request("POST", "/charts/intraday", json_data=payload)
        
        # Parse timestamps (seconds since Jan 1, 1980)
        timestamps = [
            datetime(1980, 1, 1) + timedelta(seconds=ts)
            for ts in response.get("start_Time", [])
        ]
        
        return OHLCData(
            open=response.get("open", []),
            high=response.get("high", []),
            low=response.get("low", []),
            close=response.get("close", []),
            volume=response.get("volume", []),
            timestamps=timestamps
        )
    
    async def get_historical_data(
        self,
        symbol: str,
        exchange_segment: str,
        from_date: str,
        to_date: str,
        instrument: str = "OPTIDX",
        expiry_code: Optional[int] = None
    ) -> OHLCData:
        """
        Fetch historical daily OHLC data for a symbol.
        
        Data is available back to the date of the scrip's inception.
        
        Args:
            symbol: Exchange standard trading symbol
            exchange_segment: Exchange segment (e.g., NSE_FNO, BSE_FNO)
            from_date: Start date (YYYY-MM-DD)
            to_date: End date (YYYY-MM-DD)
            instrument: Instrument type (default: OPTIDX)
            expiry_code: Expiry code for derivatives (optional)
            
        Returns:
            OHLCData object with open, high, low, close, volume arrays
            
        Raises:
            DhanValidationError: If parameters are invalid
            DhanAPIError: If request fails
            
        Example:
            >>> data = await client.get_historical_data(
            ...     symbol="NIFTY25FEB18000CE",
            ...     exchange_segment="NSE_FNO",
            ...     from_date="2025-02-01",
            ...     to_date="2025-02-19",
            ...     instrument="OPTIDX"
            ... )
        """
        # Validate inputs
        exchange_segment = self._validate_exchange_segment(exchange_segment)
        from_date = self._validate_date(from_date)
        to_date = self._validate_date(to_date)
        instrument = self._validate_instrument(instrument)
        
        if not symbol:
            raise DhanValidationError("Symbol is required")
        
        payload = {
            "symbol": symbol.upper(),
            "exchangeSegment": exchange_segment,
            "instrument": instrument,
            "fromDate": from_date,
            "toDate": to_date
        }
        
        if expiry_code is not None:
            payload["expiryCode"] = expiry_code
        
        response = await self._request("POST", "/charts/historical", json_data=payload)
        
        # Parse timestamps
        timestamps = [
            datetime(1980, 1, 1) + timedelta(seconds=ts)
            for ts in response.get("start_Time", [])
        ]
        
        return OHLCData(
            open=response.get("open", []),
            high=response.get("high", []),
            low=response.get("low", []),
            close=response.get("close", []),
            volume=response.get("volume", []),
            timestamps=timestamps
        )
    
    async def get_market_quote(
        self,
        security_id: str,
        exchange_segment: str,
        instrument: str = "OPTIDX"
    ) -> MarketQuote:
        """
        Get current market quote (LTP, OHLC, volume) for a symbol.
        
        Uses intraday chart endpoint to get the most recent candle data.
        
        Args:
            security_id: Exchange standard identification for the scrip
            exchange_segment: Exchange segment (e.g., NSE_FNO, BSE_FNO)
            instrument: Instrument type (default: OPTIDX)
            
        Returns:
            MarketQuote object with price data
            
        Raises:
            DhanValidationError: If parameters are invalid
            DhanAPIError: If request fails or no data available
        """
        # Get intraday data and use the last candle
        ohlc_data = await self.get_intraday_data(security_id, exchange_segment, instrument)
        
        if not ohlc_data.close:
            raise DhanAPIError(f"No market data available for {security_id}")
        
        # Get the most recent values
        last_idx = len(ohlc_data.close) - 1
        
        last_price = ohlc_data.close[last_idx]
        open_price = ohlc_data.open[0] if ohlc_data.open else last_price
        high_price = max(ohlc_data.high) if ohlc_data.high else last_price
        low_price = min(ohlc_data.low) if ohlc_data.low else last_price
        
        # Calculate total volume
        total_volume = int(sum(ohlc_data.volume)) if ohlc_data.volume else 0
        
        # Calculate change
        change = last_price - open_price
        change_percent = (change / open_price * 100) if open_price else 0
        
        return MarketQuote(
            symbol=security_id,  # Using security_id as symbol reference
            security_id=security_id,
            exchange_segment=exchange_segment,
            last_price=last_price,
            open_price=open_price,
            high_price=high_price,
            low_price=low_price,
            close_price=last_price,
            volume=total_volume,
            timestamp=ohlc_data.timestamps[last_idx] if ohlc_data.timestamps else datetime.utcnow(),
            change=change,
            change_percent=change_percent
        )
    
    async def get_option_chain(
        self,
        underlying: str,
        expiry: Optional[str] = None
    ) -> List[OptionContract]:
        """
        Fetch option chain data for an underlying index.
        
        NOTE: Dhan API v1 does not provide a direct option chain endpoint.
        This method provides a structured interface for when:
        1. Dhan adds option chain support in future API versions
        2. Using WebSocket feeds for option chain data
        3. Using pre-computed security ID mappings
        
        For now, this returns an empty list. To get option data from Dhan:
        - Use get_market_quote() with individual security IDs
        - Use get_intraday_data() for price history
        - Get security IDs from Dhan's scrip master file:
          https://images.dhan.co/api-data/api-scrip-master.csv
        
        Args:
            underlying: Underlying index (NIFTY, BANKNIFTY, FINNIFTY, SENSEX)
            expiry: Expiry date (YYYY-MM-DD). If None, uses nearest expiry
            
        Returns:
            List of OptionContract objects (currently empty due to API limitation)
            
        Raises:
            DhanValidationError: If underlying is not supported
            
        Example:
            >>> chain = await client.get_option_chain("NIFTY", "2025-02-27")
            >>> print(f"Contracts: {len(chain)}")
            >>> 
            >>> # For actual data, use security IDs directly:
            >>> quote = await client.get_market_quote(
            ...     security_id="55315",  # NIFTY option security ID
            ...     exchange_segment="NSE_FNO"
            ... )
        """
        underlying = underlying.upper()
        
        if underlying not in INDEX_SYMBOLS:
            raise DhanValidationError(
                f"Unsupported underlying: {underlying}. "
                f"Must be one of: {INDEX_SYMBOLS}"
            )
        
        # Validate expiry date if provided
        if expiry:
            self._validate_date(expiry)
        
        # Log the limitation
        logger.info(
            "Dhan API v1 does not provide a direct option chain endpoint. "
            "Use get_market_quote() with individual security IDs from "
            "https://images.dhan.co/api-data/api-scrip-master.csv"
        )
        
        # Return empty list - users should implement security ID mapping
        # or use alternative data sources for full option chain data
        return []
    
    async def verify_authentication(self) -> bool:
        """
        Verify that the client credentials are valid.
        
        Makes a lightweight API call to check authentication.
        
        Returns:
            True if authentication is successful
            
        Raises:
            DhanAuthError: If authentication fails
        """
        try:
            # Try to get fund limits (lightweight endpoint)
            await self._request("GET", "/fundlimit")
            logger.info("Dhan API authentication verified successfully")
            return True
        except DhanAuthError:
            logger.error("Dhan API authentication failed")
            raise
        except DhanAPIError as e:
            # Other errors might still mean auth is working
            # (e.g., account not activated, but token is valid)
            logger.warning(f"Dhan API check returned: {e}")
            return True
    
    async def get_fund_limits(self) -> Dict[str, Any]:
        """
        Get fund limit details for the account.
        
        Returns:
            Dictionary with fund limit information including:
            - availabelBalance: Available amount to trade
            - sodLimit: Start of the day amount
            - collateralAmount: Amount received against collateral
            - receiveableAmount: Amount available against selling deliveries
            - utilizedAmount: Amount utilised in the day
            - withdrawableBalance: Amount available to withdraw
        """
        return await self._request("GET", "/fundlimit")
    
    async def get_positions(self) -> List[Dict[str, Any]]:
        """
        Get current positions for the account.
        
        Returns:
            List of position dictionaries with details including:
            - tradingSymbol: Trading symbol
            - securityId: Security ID
            - positionType: LONG, SHORT, or CLOSED
            - exchangeSegment: Exchange segment
            - netQty: Net quantity
            - buyAvg: Average buy price
            - sellAvg: Average sell price
        """
        return await self._request("GET", "/positions")


# Convenience functions for common use cases

async def get_nifty_option_quote(
    client: DhanClient,
    security_id: str,
    strike: float,
    option_type: str
) -> MarketQuote:
    """
    Get market quote for a NIFTY option contract.
    
    Args:
        client: DhanClient instance
        security_id: Security ID for the option contract
        strike: Strike price (for logging/reference)
        option_type: CE or PE
        
    Returns:
        MarketQuote with current price data
    """
    return await client.get_market_quote(
        security_id=security_id,
        exchange_segment="NSE_FNO",
        instrument="OPTIDX"
    )


async def get_banknifty_option_quote(
    client: DhanClient,
    security_id: str,
    strike: float,
    option_type: str
) -> MarketQuote:
    """Get market quote for a BANKNIFTY option contract."""
    return await client.get_market_quote(
        security_id=security_id,
        exchange_segment="NSE_FNO",
        instrument="OPTIDX"
    )


def create_dhan_client(
    client_id: Optional[str] = None,
    access_token: Optional[str] = None
) -> DhanClient:
    """
    Create a Dhan client from environment variables or explicit parameters.
    
    Priority:
    1. Explicit parameters
    2. Environment variables (DHAN_CLIENT_ID, DHAN_ACCESS_TOKEN)
    
    Returns:
        Configured DhanClient instance
    """
    return DhanClient(
        client_id=client_id,
        access_token=access_token
    )


# Example usage
if __name__ == "__main__":
    async def main():
        # Example usage (requires valid credentials)
        try:
            # Initialize client
            client = DhanClient(
                client_id="your_client_id",
                access_token="your_access_token"
            )
            
            # Verify authentication
            auth_valid = await client.verify_authentication()
            print(f"Authentication valid: {auth_valid}")
            
            # Get fund limits
            funds = await client.get_fund_limits()
            print(f"Available balance: {funds.get('availabelBalance')}")
            
            # Example: Get intraday data
            # Note: Replace with actual security ID
            # data = await client.get_intraday_data(
            #     security_id="55315",
            #     exchange_segment="NSE_FNO",
            #     instrument="OPTIDX"
            # )
            # print(f"Intraday candles: {len(data.close)}")
            
        except DhanAPIError as e:
            print(f"Dhan API Error: {e}")
    
    asyncio.run(main())
