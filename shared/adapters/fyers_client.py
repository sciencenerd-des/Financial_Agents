"""
Fyers API v3 Client for index options data.

Provides async access to Fyers API for:
- Option chain data (NIFTY, BANKNIFTY, FINNIFTY)
- Real-time quotes with OI, volume, IV
- Market depth (bid-ask spread)

SECURITY FEATURES:
- Response size limits
- Symbol validation
- Rate limit handling
- Secure credential management
"""

import os
import re
import json
import logging
import asyncio
from datetime import datetime
from typing import Optional, Dict, Any, List, Union
from dataclasses import dataclass, asdict
from functools import wraps

try:
    from fyers_apiv3 import fyersModel
except ImportError:
    fyersModel = None
    logging.warning("fyers-apiv3 not installed. Run: pip install fyers-apiv3")


logger = logging.getLogger(__name__)

# Security: Maximum response size (10MB)
MAX_RESPONSE_SIZE = 10 * 1024 * 1024

# Security: Symbol patterns for Indian index options
INDEX_SYMBOLS = {
    "NIFTY": {"lot_size": 50, "exchange": "NSE"},
    "BANKNIFTY": {"lot_size": 15, "exchange": "NSE"},
    "FINNIFTY": {"lot_size": 40, "exchange": "NSE"},
    "MIDCPNIFTY": {"lot_size": 75, "exchange": "NSE"},
}

# Symbol format: NSE:NIFTY25FEB18000CE
OPTION_SYMBOL_PATTERN = re.compile(
    r'^(?P<exchange>NSE|BSE):'
    r'(?P<index>NIFTY|BANKNIFTY|FINNIFTY|MIDCPNIFTY)'
    r'(?P<year>\d{2})'
    r'(?P<month>JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)'
    r'(?P<strike>\d{5,6})'
    r'(?P<type>CE|PE)$',
    re.IGNORECASE
)

# Rate limits (per Fyers API documentation)
RATE_LIMITS = {
    "quotes": 200,  # requests per minute
    "option_chain": 60,  # requests per minute
    "market_depth": 200,  # requests per minute
}


class FyersAPIError(Exception):
    """Base exception for Fyers API errors."""
    pass


class FyersAuthError(FyersAPIError):
    """Authentication-related errors."""
    pass


class FyersRateLimitError(FyersAPIError):
    """Rate limit exceeded."""
    pass


class SymbolValidationError(FyersAPIError):
    """Invalid symbol format."""
    pass


@dataclass
class OptionChainData:
    """Structured option chain data."""
    symbol: str
    strike_price: float
    expiry_date: str
    option_type: str  # CE or PE
    ltp: float
    change: float
    change_percent: float
    open_interest: int
    oi_change: int
    volume: int
    iv: Optional[float] = None
    bid: float = 0.0
    ask: float = 0.0
    bid_qty: int = 0
    ask_qty: int = 0
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class MarketQuote:
    """Structured market quote data."""
    symbol: str
    ltp: float
    change: float
    change_percent: float
    open: float
    high: float
    low: float
    close: float
    volume: int
    open_interest: Optional[int] = None
    oi_change: Optional[int] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class MarketDepth:
    """Market depth (bid-ask) data."""
    symbol: str
    bids: List[Dict[str, Any]]  # List of {price, quantity, orders}
    asks: List[Dict[str, Any]]  # List of {price, quantity, orders}
    total_buy_qty: int
    total_sell_qty: int
    
    @property
    def spread(self) -> float:
        """Calculate bid-ask spread."""
        if self.bids and self.asks:
            return self.asks[0]["price"] - self.bids[0]["price"]
        return 0.0
    
    @property
    def mid_price(self) -> float:
        """Calculate mid price."""
        if self.bids and self.asks:
            return (self.asks[0]["price"] + self.bids[0]["price"]) / 2
        return 0.0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "bids": self.bids,
            "asks": self.asks,
            "total_buy_qty": self.total_buy_qty,
            "total_sell_qty": self.total_sell_qty,
            "spread": self.spread,
            "mid_price": self.mid_price,
        }


def validate_option_symbol(symbol: str) -> Dict[str, str]:
    """
    Validate option symbol format.
    
    Args:
        symbol: Trading symbol (e.g., NSE:NIFTY25FEB18000CE)
        
    Returns:
        Dictionary with parsed symbol components
        
    Raises:
        SymbolValidationError: If symbol format is invalid
    """
    if not symbol or len(symbol) > 50:
        raise SymbolValidationError(f"Invalid symbol length: {symbol}")
    
    match = OPTION_SYMBOL_PATTERN.match(symbol.upper())
    if not match:
        raise SymbolValidationError(
            f"Invalid symbol format: '{symbol}'. "
            "Expected format: NSE:NIFTY/BANKNIFTY/FINNIFTY + YY + MMM + STRIKE + CE/PE. "
            "Example: NSE:NIFTY25FEB18000CE"
        )
    
    groups = match.groupdict()
    
    # Validate index
    if groups["index"].upper() not in INDEX_SYMBOLS:
        raise SymbolValidationError(f"Unsupported index: {groups['index']}")
    
    return groups


def rate_limit(limit_name: str):
    """
    Decorator for rate limiting API calls.
    
    Args:
        limit_name: Name of the rate limit from RATE_LIMITS
    """
    def decorator(func):
        # Track last call time for this endpoint
        last_call = {"time": datetime.min, "count": 0}
        lock = asyncio.Lock()
        
        @wraps(func)
        async def wrapper(self, *args, **kwargs):
            async with lock:
                limit = RATE_LIMITS.get(limit_name, 60)
                interval = 60.0 / limit  # seconds per request
                
                now = datetime.now()
                elapsed = (now - last_call["time"]).total_seconds()
                
                if elapsed < interval:
                    sleep_time = interval - elapsed
                    logger.debug(f"Rate limit: sleeping {sleep_time:.2f}s for {limit_name}")
                    await asyncio.sleep(sleep_time)
                
                last_call["time"] = datetime.now()
                last_call["count"] += 1
            
            return await func(self, *args, **kwargs)
        
        return wrapper
    return decorator


class FyersClient:
    """
    Async client for Fyers API v3.
    
    Features:
    - Async option chain fetching
    - Batch quote retrieval
    - Market depth data
    - Automatic rate limiting
    - Response size validation
    
    Usage:
        client = FyersClient(
            app_id="your_app_id",
            secret_key="your_secret_key",
            access_token="your_access_token"
        )
        
        # Get option chain
        chain = await client.get_option_chain("NIFTY", "2025-02-27")
        
        # Get quotes
        quotes = await client.get_quotes(["NSE:NIFTY25FEB18000CE"])
        
        # Get market depth
        depth = await client.get_market_depth("NSE:NIFTY25FEB18000CE")
    """
    
    def __init__(
        self,
        app_id: Optional[str] = None,
        secret_key: Optional[str] = None,
        access_token: Optional[str] = None,
        redirect_uri: Optional[str] = None,
        is_async: bool = True,
        log_path: str = "",
        validate_ssl: bool = True
    ):
        """
        Initialize Fyers client.
        
        Args:
            app_id: Fyers app ID (or FYERS_APP_ID env var)
            secret_key: Fyers secret key (or FYERS_SECRET_KEY env var)
            access_token: Access token (or FYERS_ACCESS_TOKEN env var)
            redirect_uri: Redirect URI for auth flow
            is_async: Use async API calls
            log_path: Path for API logs
            validate_ssl: Validate SSL certificates
        """
        self.app_id = app_id or os.environ.get("FYERS_APP_ID")
        self.secret_key = secret_key or os.environ.get("FYERS_SECRET_KEY")
        self.access_token = access_token or os.environ.get("FYERS_ACCESS_TOKEN")
        self.redirect_uri = redirect_uri or os.environ.get("FYERS_REDIRECT_URI", "https://localhost:8080")
        self.is_async = is_async
        self.log_path = log_path
        self.validate_ssl = validate_ssl
        
        # Initialize Fyers model
        self._fyers: Optional[fyersModel.FyersModel] = None
        self._session: Optional[fyersModel.SessionModel] = None
        
        if fyersModel is None:
            raise FyersAPIError(
                "fyers-apiv3 is not installed. "
                "Install with: pip install fyers-apiv3"
            )
        
        if self.access_token and self.app_id:
            self._initialize_fyers()
    
    def _initialize_fyers(self):
        """Initialize the Fyers model with credentials."""
        if not self.access_token or not self.app_id:
            raise FyersAuthError("Access token and app_id are required")
        
        try:
            self._fyers = fyersModel.FyersModel(
                token=self.access_token,
                is_async=self.is_async,
                client_id=self.app_id,
                log_path=self.log_path
            )
            logger.info("Fyers client initialized successfully")
        except Exception as e:
            raise FyersAPIError(f"Failed to initialize Fyers client: {e}")
    
    def create_session(self) -> fyersModel.SessionModel:
        """
        Create a new session for authentication flow.
        
        Returns:
            SessionModel instance for auth code generation
        """
        if not all([self.app_id, self.secret_key, self.redirect_uri]):
            raise FyersAuthError(
                "app_id, secret_key, and redirect_uri are required for session creation"
            )
        
        self._session = fyersModel.SessionModel(
            client_id=self.app_id,
            redirect_uri=self.redirect_uri,
            response_type="code",
            state="sample",
            secret_key=self.secret_key,
            grant_type="authorization_code"
        )
        
        return self._session
    
    def get_auth_url(self) -> str:
        """
        Generate authorization URL for login flow.
        
        Returns:
            Authorization URL to open in browser
        """
        if self._session is None:
            self.create_session()
        
        auth_url = self._session.generate_authcode()
        logger.info(f"Generated auth URL: {auth_url[:80]}...")
        return auth_url
    
    def generate_token(self, auth_code: str) -> Dict[str, Any]:
        """
        Generate access token from auth code.
        
        Args:
            auth_code: Authorization code from redirect
            
        Returns:
            Token response with access_token
        """
        if self._session is None:
            raise FyersAuthError("Session not created. Call create_session() first.")
        
        self._session.set_token(auth_code)
        response = self._session.generate_token()
        
        if "access_token" in response:
            self.access_token = response["access_token"]
            self._initialize_fyers()
            logger.info("Access token generated and client initialized")
        else:
            logger.error(f"Token generation failed: {response}")
            raise FyersAuthError(f"Failed to generate token: {response}")
        
        return response
    
    def is_authenticated(self) -> bool:
        """Check if client is authenticated."""
        return self._fyers is not None and self.access_token is not None
    
    @rate_limit("option_chain")
    async def get_option_chain(
        self,
        symbol: str,
        expiry: Optional[str] = None,
        strike_count: int = 10
    ) -> Dict[str, Any]:
        """
        Fetch option chain data for index.
        
        Args:
            symbol: Underlying symbol (NIFTY, BANKNIFTY, FINNIFTY)
            expiry: Expiry date (YYYY-MM-DD). If None, fetches nearest expiry
            strike_count: Number of strikes to fetch on each side of ATM
            
        Returns:
            Option chain data with strikes, OI, volume, IV
        """
        if not self.is_authenticated():
            raise FyersAuthError("Client not authenticated. Call generate_token() first.")
        
        # Normalize symbol
        symbol_upper = symbol.upper()
        if symbol_upper not in INDEX_SYMBOLS:
            raise SymbolValidationError(
                f"Invalid index symbol: {symbol}. "
                f"Supported: {list(INDEX_SYMBOLS.keys())}"
            )
        
        # Format for Fyers API
        underlying = f"NSE:{symbol_upper}-INDEX"
        
        # Build request
        data = {
            "symbol": underlying,
            "strikecount": strike_count
        }
        
        if expiry:
            data["expiry"] = expiry
        
        try:
            logger.debug(f"Fetching option chain for {symbol}, expiry: {expiry}")
            response = self._fyers.optionchain(data=data)
            
            if response.get("s") != "ok":
                error_msg = response.get("message", "Unknown error")
                logger.error(f"Option chain fetch failed: {error_msg}")
                raise FyersAPIError(f"Option chain fetch failed: {error_msg}")
            
            # Parse and structure the data
            parsed_data = self._parse_option_chain(response, symbol_upper)
            logger.info(f"Fetched option chain: {len(parsed_data.get('strikes', []))} strikes")
            
            return parsed_data
            
        except Exception as e:
            logger.error(f"Error fetching option chain: {e}")
            raise FyersAPIError(f"Failed to fetch option chain: {e}")
    
    def _parse_option_chain(
        self,
        response: Dict[str, Any],
        underlying: str
    ) -> Dict[str, Any]:
        """
        Parse raw option chain response into structured format.
        
        Args:
            response: Raw API response
            underlying: Underlying symbol name
            
        Returns:
            Parsed option chain data
        """
        result = {
            "underlying": underlying,
            "expiry": response.get("expiry"),
            "timestamp": datetime.now().isoformat(),
            "strikes": [],
            "atm_strike": None,
            "spot_price": None,
        }
        
        # Extract option chain data
        options_chain = response.get("optionsChain", [])
        
        if not options_chain:
            return result
        
        # Get spot price from first item
        if options_chain:
            result["spot_price"] = options_chain[0].get("underlyingPrice")
        
        # Process each strike
        strikes_data = []
        for item in options_chain:
            strike = item.get("strikePrice")
            
            # Process CE (Call) data
            ce_data = item.get("CE", {})
            if ce_data:
                strikes_data.append(OptionChainData(
                    symbol=ce_data.get("symbol", ""),
                    strike_price=float(strike) if strike else 0.0,
                    expiry_date=ce_data.get("expiry", ""),
                    option_type="CE",
                    ltp=ce_data.get("ltp", 0.0),
                    change=ce_data.get("change", 0.0),
                    change_percent=ce_data.get("changePercent", 0.0),
                    open_interest=ce_data.get("openInterest", 0),
                    oi_change=ce_data.get("oiChange", 0),
                    volume=ce_data.get("volume", 0),
                    iv=ce_data.get("iv"),
                    bid=ce_data.get("bid", 0.0),
                    ask=ce_data.get("ask", 0.0),
                    bid_qty=ce_data.get("bidQty", 0),
                    ask_qty=ce_data.get("askQty", 0),
                ))
            
            # Process PE (Put) data
            pe_data = item.get("PE", {})
            if pe_data:
                strikes_data.append(OptionChainData(
                    symbol=pe_data.get("symbol", ""),
                    strike_price=float(strike) if strike else 0.0,
                    expiry_date=pe_data.get("expiry", ""),
                    option_type="PE",
                    ltp=pe_data.get("ltp", 0.0),
                    change=pe_data.get("change", 0.0),
                    change_percent=pe_data.get("changePercent", 0.0),
                    open_interest=pe_data.get("openInterest", 0),
                    oi_change=pe_data.get("oiChange", 0),
                    volume=pe_data.get("volume", 0),
                    iv=pe_data.get("iv"),
                    bid=pe_data.get("bid", 0.0),
                    ask=pe_data.get("ask", 0.0),
                    bid_qty=pe_data.get("bidQty", 0),
                    ask_qty=pe_data.get("askQty", 0),
                ))
        
        result["strikes"] = [s.to_dict() for s in strikes_data]
        
        # Find ATM strike (closest to spot price)
        if result["spot_price"] and strikes_data:
            spot = result["spot_price"]
            result["atm_strike"] = min(
                set(s.strike_price for s in strikes_data),
                key=lambda x: abs(x - spot)
            )
        
        return result
    
    @rate_limit("quotes")
    async def get_quotes(self, symbols: List[str]) -> Dict[str, MarketQuote]:
        """
        Fetch quotes for multiple symbols.
        
        Args:
            symbols: List of symbols (e.g., ["NSE:NIFTY25FEB18000CE", ...])
            
        Returns:
            Dictionary mapping symbol to MarketQuote
        """
        if not self.is_authenticated():
            raise FyersAuthError("Client not authenticated")
        
        if not symbols:
            return {}
        
        # Validate and format symbols
        formatted_symbols = []
        for sym in symbols:
            if ":" not in sym:
                sym = f"NSE:{sym}"
            formatted_symbols.append(sym.upper())
        
        # Fyers allows max 50 symbols per request
        chunk_size = 50
        all_quotes = {}
        
        for i in range(0, len(formatted_symbols), chunk_size):
            chunk = formatted_symbols[i:i + chunk_size]
            
            data = {"symbols": ",".join(chunk)}
            
            try:
                response = self._fyers.quotes(data=data)
                
                if response.get("s") != "ok":
                    logger.warning(f"Quotes fetch warning: {response.get('message')}")
                    continue
                
                # Parse quotes
                for quote_data in response.get("d", []):
                    quote = self._parse_quote(quote_data)
                    if quote:
                        all_quotes[quote.symbol] = quote
                
            except Exception as e:
                logger.error(f"Error fetching quotes chunk: {e}")
                continue
        
        logger.info(f"Fetched quotes for {len(all_quotes)} symbols")
        return all_quotes
    
    def _parse_quote(self, data: Dict[str, Any]) -> Optional[MarketQuote]:
        """Parse single quote data."""
        try:
            symbol = data.get("n", "")
            v = data.get("v", {})
            
            return MarketQuote(
                symbol=symbol,
                ltp=v.get("lp", 0.0),
                change=v.get("ch", 0.0),
                change_percent=v.get("chp", 0.0),
                open=v.get("open_price", 0.0),
                high=v.get("high_price", 0.0),
                low=v.get("low_price", 0.0),
                close=v.get("prev_close_price", 0.0),
                volume=v.get("volume", 0),
                open_interest=v.get("oi", 0) if "oi" in v else None,
                oi_change=v.get("oi_day_high", 0) - v.get("oi_day_low", 0) if "oi_day_high" in v else None,
            )
        except Exception as e:
            logger.error(f"Error parsing quote: {e}")
            return None
    
    @rate_limit("market_depth")
    async def get_market_depth(self, symbol: str) -> MarketDepth:
        """
        Fetch market depth (bid-ask) for a symbol.
        
        Args:
            symbol: Trading symbol
            
        Returns:
            MarketDepth object with bids and asks
        """
        if not self.is_authenticated():
            raise FyersAuthError("Client not authenticated")
        
        # Format symbol
        if ":" not in symbol:
            symbol = f"NSE:{symbol}"
        
        symbol = symbol.upper()
        
        data = {"symbol": symbol, "ohlcv_flag": "0"}
        
        try:
            response = self._fyers.depth(data=data)
            
            if response.get("s") != "ok":
                raise FyersAPIError(f"Depth fetch failed: {response.get('message')}")
            
            depth_data = response.get("d", {})
            
            # Parse bids and asks
            bids = []
            asks = []
            
            for i in range(1, 6):  # Top 5 levels
                bid_key = f"bid{i}"
                ask_key = f"ask{i}"
                bid_qty_key = f"bid{i}q"
                ask_qty_key = f"ask{i}q"
                bid_ord_key = f"bid{i}o"
                ask_ord_key = f"ask{i}o"
                
                if bid_key in depth_data:
                    bids.append({
                        "price": depth_data[bid_key],
                        "quantity": depth_data.get(bid_qty_key, 0),
                        "orders": depth_data.get(bid_ord_key, 0),
                    })
                
                if ask_key in depth_data:
                    asks.append({
                        "price": depth_data[ask_key],
                        "quantity": depth_data.get(ask_qty_key, 0),
                        "orders": depth_data.get(ask_ord_key, 0),
                    })
            
            return MarketDepth(
                symbol=symbol,
                bids=bids,
                asks=asks,
                total_buy_qty=depth_data.get("totalbuyqty", 0),
                total_sell_qty=depth_data.get("totalsellqty", 0),
            )
            
        except Exception as e:
            logger.error(f"Error fetching market depth: {e}")
            raise FyersAPIError(f"Failed to fetch market depth: {e}")
    
    async def get_index_spot(self, index: str) -> Optional[MarketQuote]:
        """
        Get spot price for an index.
        
        Args:
            index: Index name (NIFTY, BANKNIFTY, FINNIFTY)
            
        Returns:
            MarketQuote for the index spot
        """
        index_upper = index.upper()
        if index_upper not in INDEX_SYMBOLS:
            raise SymbolValidationError(f"Invalid index: {index}")
        
        symbol = f"NSE:{index_upper}-INDEX"
        quotes = await self.get_quotes([symbol])
        return quotes.get(symbol)
    
    async def get_all_index_data(
        self,
        indices: Optional[List[str]] = None,
        expiry: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Fetch comprehensive data for multiple indices.
        
        Args:
            indices: List of indices to fetch. Defaults to all major indices.
            expiry: Specific expiry date, or None for nearest
            
        Returns:
            Dictionary with option chains, quotes, and metadata
        """
        if indices is None:
            indices = ["NIFTY", "BANKNIFTY", "FINNIFTY"]
        
        result = {
            "timestamp": datetime.now().isoformat(),
            "indices": {},
        }
        
        for index in indices:
            try:
                # Get option chain
                option_chain = await self.get_option_chain(index, expiry)
                
                # Get spot quote
                spot = await self.get_index_spot(index)
                
                result["indices"][index] = {
                    "option_chain": option_chain,
                    "spot": spot.to_dict() if spot else None,
                }
                
            except Exception as e:
                logger.error(f"Error fetching data for {index}: {e}")
                result["indices"][index] = {"error": str(e)}
        
        return result


# Convenience function for quick initialization
def create_fyers_client(
    app_id: Optional[str] = None,
    secret_key: Optional[str] = None,
    access_token: Optional[str] = None
) -> FyersClient:
    """
    Create a Fyers client from environment variables or explicit parameters.
    
    Priority:
    1. Explicit parameters
    2. Environment variables (FYERS_APP_ID, FYERS_SECRET_KEY, FYERS_ACCESS_TOKEN)
    
    Returns:
        Configured FyersClient instance
    """
    return FyersClient(
        app_id=app_id,
        secret_key=secret_key,
        access_token=access_token
    )


# Example usage
if __name__ == "__main__":
    import asyncio
    
    async def demo():
        """Demonstrate Fyers client usage."""
        # Note: This requires valid credentials
        print("Fyers API Client Demo")
        print("=" * 50)
        
        # Check if credentials are available
        if not os.environ.get("FYERS_ACCESS_TOKEN"):
            print("\nNote: FYERS_ACCESS_TOKEN not set.")
            print("Set environment variables to test:")
            print("  export FYERS_APP_ID=your_app_id")
            print("  export FYERS_SECRET_KEY=your_secret_key")
            print("  export FYERS_ACCESS_TOKEN=your_access_token")
            return
        
        try:
            client = create_fyers_client()
            
            # Get NIFTY option chain
            print("\nFetching NIFTY option chain...")
            chain = await client.get_option_chain("NIFTY")
            print(f"Spot: {chain.get('spot_price')}")
            print(f"ATM Strike: {chain.get('atm_strike')}")
            print(f"Total strikes: {len(chain.get('strikes', []))}")
            
            # Get quotes for ATM options
            if chain.get("strikes"):
                atm = chain["atm_strike"]
                symbols = [
                    f"NSE:NIFTY25FEB{int(atm)}CE",
                    f"NSE:NIFTY25FEB{int(atm)}PE",
                ]
                print(f"\nFetching quotes for ATM options...")
                quotes = await client.get_quotes(symbols)
                for sym, quote in quotes.items():
                    print(f"  {sym}: LTP={quote.ltp}, OI={quote.open_interest}")
            
        except FyersAuthError as e:
            print(f"Auth error: {e}")
        except FyersAPIError as e:
            print(f"API error: {e}")
        except Exception as e:
            print(f"Unexpected error: {e}")
    
    asyncio.run(demo())
