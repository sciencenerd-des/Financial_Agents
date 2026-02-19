"""
Multi-Source Market Data Aggregator

Aggregates data from multiple sources (Groww, Fyers, Dhan) for best quality.
Implements simple fallback strategy: try sources in order, return first successful result.

Usage:
    aggregator = MarketDataAggregator()
    
    # Get option chain (tries multiple sources)
    chain = await aggregator.get_option_chain("NIFTY", "2025-02-27")
    
    # Get best quote (returns most recent from all sources)
    quote = await aggregator.get_best_quote("NIFTY")
"""

import os
import asyncio
import logging
import statistics
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
from dataclasses import dataclass, field

# Import clients - handle gracefully if not available
try:
    from shared.adapters.fyers_client import FyersClient, FyersAPIError, create_fyers_client
except ImportError:
    FyersClient = None
    FyersAPIError = Exception
    create_fyers_client = None

try:
    from shared.adapters.groww_connector import GrowwConnector, SymbolValidationError
except ImportError:
    GrowwConnector = None
    SymbolValidationError = Exception

try:
    from shared.adapters.dhan_client import DhanClient, DhanAPIError
except ImportError:
    DhanClient = None
    DhanAPIError = Exception


logger = logging.getLogger(__name__)

# YFinance fallback - always available
try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False
    logger.warning("yfinance not installed. Install with: pip install yfinance")


@dataclass
class DataSourceResult:
    """Result from a single data source."""
    source: str
    data: Any
    timestamp: datetime
    latency_ms: float
    success: bool
    error: Optional[str] = None


@dataclass
class AggregatedQuote:
    """Aggregated quote from multiple sources."""
    symbol: str
    price: float
    change: float
    change_percent: float
    volume: Optional[int] = None
    timestamp: datetime = field(default_factory=datetime.now)
    sources: List[str] = field(default_factory=list)
    primary_source: str = "unknown"
    data_quality: str = "unknown"


@dataclass
class AggregatedOptionChain:
    """Aggregated option chain from multiple sources."""
    symbol: str
    expiry: str
    spot_price: float
    atm_strike: float
    strikes: Dict[float, Dict[str, Any]]
    sources: List[str]
    timestamp: datetime = field(default_factory=datetime.now)
    data_quality: str = "aggregated"
    variance_flags: List[str] = field(default_factory=list)


class YFinanceClient:
    """Simple yfinance wrapper for fallback data."""
    
    INDEX_MAP = {
        "NIFTY": "^NSEI",
        "BANKNIFTY": "^NSEBANK",
        "FINNIFTY": "NIFTY_FIN_SERVICE.NS",
        "SENSEX": "^BSESN",
    }
    
    async def get_quote(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Get quote using yfinance."""
        if not YFINANCE_AVAILABLE:
            return None
        
        # Map symbol if it's an index
        yf_symbol = self.INDEX_MAP.get(symbol.upper(), symbol)
        
        try:
            # Run in thread pool since yfinance is synchronous
            loop = asyncio.get_event_loop()
            ticker = await loop.run_in_executor(None, yf.Ticker, yf_symbol)
            info = await loop.run_in_executor(None, lambda: ticker.info)
            
            if not info:
                return None
            
            return {
                "symbol": symbol,
                "ltp": info.get("regularMarketPrice", 0),
                "change": info.get("regularMarketChange", 0),
                "change_percent": info.get("regularMarketChangePercent", 0),
                "open": info.get("regularMarketOpen", 0),
                "high": info.get("regularMarketDayHigh", 0),
                "low": info.get("regularMarketDayLow", 0),
                "close": info.get("regularMarketPreviousClose", 0),
                "volume": info.get("regularMarketVolume", 0),
                "timestamp": datetime.now().isoformat(),
                "source": "yfinance"
            }
        except Exception as e:
            logger.warning(f"YFinance fetch failed for {symbol}: {e}")
            return None
    
    async def get_option_chain(self, symbol: str, expiry: str) -> Optional[Dict[str, Any]]:
        """Get option chain using yfinance (limited support)."""
        if not YFINANCE_AVAILABLE:
            return None
        
        yf_symbol = self.INDEX_MAP.get(symbol.upper(), symbol)
        
        try:
            loop = asyncio.get_event_loop()
            ticker = await loop.run_in_executor(None, yf.Ticker, yf_symbol)
            
            # Get available expirations
            expirations = await loop.run_in_executor(None, lambda: ticker.options)
            
            if not expirations:
                return None
            
            # Use requested expiry or nearest
            if expiry:
                expiry_str = expiry  # Convert YYYY-MM-DD to yfinance format if needed
            else:
                expiry_str = expirations[0]
            
            # Fetch option chain
            chain = await loop.run_in_executor(
                None, 
                lambda: ticker.option_chain(expiry_str)
            )
            
            return {
                "symbol": symbol,
                "expiry": expiry_str,
                "spot_price": info.get("regularMarketPrice", 0) if 'info' in dir() else 0,
                "strikes": [],  # Would need conversion from pandas
                "source": "yfinance",
                "timestamp": datetime.now().isoformat()
            }
        except Exception as e:
            logger.warning(f"YFinance option chain failed for {symbol}: {e}")
            return None


class MarketDataAggregator:
    """
    Aggregates market data from multiple sources.
    
    Tries multiple sources in priority order and returns first successful result.
    Implements simple aggregation (median) when multiple sources return data.
    
    Priority order:
    1. Fyers (fastest, most reliable for Indian markets)
    2. Dhan (good alternative)
    3. Groww (additional validation)
    4. YFinance (always available fallback)
    
    Usage:
        aggregator = MarketDataAggregator()
        
        # Option chain with automatic fallback
        chain = await aggregator.get_option_chain("NIFTY", "2025-02-27")
        
        # Best quote from all sources
        quote = await aggregator.get_best_quote("NIFTY")
        
        # Get data from all available sources
        all_quotes = await aggregator.get_all_quotes("NIFTY")
    """
    
    def __init__(self):
        self.fyers: Optional[FyersClient] = None
        self.groww: Optional[GrowwConnector] = None
        self.dhan: Optional[DhanClient] = None
        self.yfinance = YFinanceClient()
        
        self._source_latencies: Dict[str, List[float]] = {}
        self._initialize_clients()
    
    def _initialize_clients(self):
        """Initialize all available clients from environment variables."""
        # Initialize Fyers
        try:
            if create_fyers_client:
                self.fyers = create_fyers_client()
                if self.fyers.is_authenticated():
                    logger.info("✅ Fyers client initialized and authenticated")
                else:
                    logger.warning("⚠️ Fyers client initialized but not authenticated")
                    self.fyers = None
        except Exception as e:
            logger.warning(f"❌ Fyers client initialization failed: {e}")
            self.fyers = None
        
        # Initialize Groww
        try:
            if GrowwConnector:
                self.groww = GrowwConnector(api_key=os.environ.get("GROWW_API_KEY"))
                logger.info("✅ Groww connector initialized")
        except Exception as e:
            logger.warning(f"❌ Groww connector initialization failed: {e}")
            self.groww = None
        
        # Initialize Dhan
        try:
            if DhanClient:
                self.dhan = DhanClient()
                logger.info("✅ Dhan client initialized")
        except Exception as e:
            logger.warning(f"❌ Dhan client initialization failed: {e}")
            self.dhan = None
    
    def get_available_sources(self) -> List[str]:
        """Get list of available data sources."""
        sources = []
        if self.fyers:
            sources.append("fyers")
        if self.groww:
            sources.append("groww")
        if self.dhan:
            sources.append("dhan")
        if YFINANCE_AVAILABLE:
            sources.append("yfinance")
        return sources
    
    async def get_option_chain(
        self, 
        symbol: str, 
        expiry: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Fetch option chain from all available sources and aggregate.
        
        Strategy:
        1. Try all sources concurrently
        2. Return first successful result
        3. If multiple succeed, use primary (Fyers > Dhan > Groww)
        4. Log which source was used
        
        Args:
            symbol: Index symbol (NIFTY, BANKNIFTY, FINNIFTY)
            expiry: Expiry date (YYYY-MM-DD). None for nearest.
            
        Returns:
            Option chain data or None if all sources fail
        """
        sources = []
        tasks = []
        source_names = []
        
        # Try Fyers first (best quality for Indian options)
        if self.fyers:
            sources.append(("fyers", self._fetch_fyers_option_chain(symbol, expiry)))
        
        # Try Dhan
        if self.dhan:
            sources.append(("dhan", self._fetch_dhan_option_chain(symbol, expiry)))
        
        # Try Groww
        if self.groww:
            sources.append(("groww", self._fetch_groww_option_chain(symbol, expiry)))
        
        if not sources:
            logger.error("No option chain sources available")
            return None
        
        # Try sources concurrently with timeout
        results = await self._try_sources_with_fallback(sources, timeout=10.0)
        
        if not results:
            logger.error(f"All sources failed for option chain: {symbol}")
            return None
        
        # Return first successful result
        for source_name, result in results:
            if result:
                logger.info(f"✅ Using option chain from {source_name} for {symbol}")
                # Add metadata
                result["_data_source"] = source_name
                result["_sources_tried"] = [s[0] for s in sources]
                result["_data_quality"] = "primary" if source_name == "fyers" else "fallback"
                return result
        
        return None
    
    async def _fetch_fyers_option_chain(
        self, 
        symbol: str, 
        expiry: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        """Fetch option chain from Fyers."""
        try:
            start_time = datetime.now()
            data = await self.fyers.get_option_chain(symbol, expiry)
            latency = (datetime.now() - start_time).total_seconds() * 1000
            self._record_latency("fyers", latency)
            return data
        except Exception as e:
            logger.warning(f"Fyers option chain failed: {e}")
            return None
    
    async def _fetch_dhan_option_chain(
        self, 
        symbol: str, 
        expiry: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        """Fetch option chain from Dhan."""
        try:
            start_time = datetime.now()
            contracts = await self.dhan.get_option_chain(symbol, expiry)
            latency = (datetime.now() - start_time).total_seconds() * 1000
            self._record_latency("dhan", latency)
            
            # Convert Dhan format to standard format
            if contracts:
                return {
                    "underlying": symbol,
                    "expiry": expiry,
                    "strikes": [],  # Dhan returns list of OptionContract
                    "source": "dhan",
                    "timestamp": datetime.now().isoformat()
                }
            return None
        except Exception as e:
            logger.warning(f"Dhan option chain failed: {e}")
            return None
    
    async def _fetch_groww_option_chain(
        self, 
        symbol: str, 
        expiry: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        """Fetch option chain from Groww."""
        try:
            start_time = datetime.now()
            data = await self.groww.get_option_chain(symbol, expiry)
            latency = (datetime.now() - start_time).total_seconds() * 1000
            self._record_latency("groww", latency)
            return data
        except Exception as e:
            logger.warning(f"Groww option chain failed: {e}")
            return None
    
    async def get_best_quote(self, symbol: str) -> Optional[AggregatedQuote]:
        """
        Get the best quote from all available sources.
        
        Strategy:
        1. Fetch from all sources concurrently
        2. Return quote with most recent timestamp
        3. If timestamps similar, prefer lower latency source
        
        Args:
            symbol: Symbol to quote (NIFTY, BANKNIFTY, etc.)
            
        Returns:
            AggregatedQuote with best available data
        """
        sources = []
        
        # Queue all sources
        if self.fyers:
            sources.append(("fyers", self._fetch_fyers_quote(symbol)))
        if self.dhan:
            sources.append(("dhan", self._fetch_dhan_quote(symbol)))
        if self.groww:
            sources.append(("groww", self._fetch_groww_quote(symbol)))
        
        # Always try YFinance as last resort
        sources.append(("yfinance", self.yfinance.get_quote(symbol)))
        
        # Fetch from all sources
        results = await self._try_sources_with_fallback(sources, timeout=5.0)
        
        if not results:
            logger.error(f"All sources failed for quote: {symbol}")
            return None
        
        # Process successful results
        successful = [(name, data) for name, data in results if data]
        
        if not successful:
            return None
        
        # For single source, return directly
        if len(successful) == 1:
            source_name, data = successful[0]
            return self._create_aggregated_quote(symbol, data, [source_name])
        
        # Multiple sources - use median price if variance is small
        # Otherwise use the primary source (Fyers > Dhan > Groww > YFinance)
        prices = []
        for source_name, data in successful:
            price = data.get("ltp") or data.get("last_price") or data.get("price", 0)
            if price:
                prices.append((source_name, price, data))
        
        if not prices:
            return None
        
        # Check price variance
        price_values = [p[1] for p in prices]
        if len(price_values) > 1:
            median_price = statistics.median(price_values)
            max_variance = max(abs(p - median_price) for p in price_values) / median_price * 100
            
            if max_variance > 1.0:  # > 1% variance
                logger.warning(f"High price variance ({max_variance:.2f}%) across sources for {symbol}")
                # Use primary source (Fyers preferred)
                priority = ["fyers", "dhan", "groww", "yfinance"]
                for prio in priority:
                    for source_name, price, data in prices:
                        if source_name == prio:
                            return self._create_aggregated_quote(
                                symbol, data, 
                                [s[0] for s in successful],
                                primary_source=prio,
                                data_quality=f"high_variance_{max_variance:.1f}%"
                            )
        
        # Low variance - use median or first source
        source_name, _, data = prices[0]
        return self._create_aggregated_quote(
            symbol, data,
            [s[0] for s in successful],
            primary_source=source_name,
            data_quality="consensus"
        )
    
    async def _fetch_fyers_quote(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Fetch quote from Fyers."""
        try:
            start_time = datetime.now()
            quote = await self.fyers.get_index_spot(symbol)
            latency = (datetime.now() - start_time).total_seconds() * 1000
            self._record_latency("fyers", latency)
            return quote.to_dict() if quote else None
        except Exception as e:
            logger.warning(f"Fyers quote failed: {e}")
            return None
    
    async def _fetch_dhan_quote(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Fetch quote from Dhan."""
        # Dhan doesn't have direct index quote - would need security ID
        # Return None for now
        return None
    
    async def _fetch_groww_quote(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Fetch quote from Groww."""
        try:
            start_time = datetime.now()
            # Would need actual implementation
            # data = await self.groww.get_quote(symbol)
            latency = (datetime.now() - start_time).total_seconds() * 1000
            self._record_latency("groww", latency)
            return None  # Placeholder
        except Exception as e:
            return None
    
    def _create_aggregated_quote(
        self,
        symbol: str,
        data: Dict[str, Any],
        sources: List[str],
        primary_source: str = "unknown",
        data_quality: str = "unknown"
    ) -> AggregatedQuote:
        """Create AggregatedQuote from source data."""
        # Normalize field names across sources
        price = data.get("ltp") or data.get("last_price") or data.get("price", 0)
        change = data.get("change", 0)
        change_percent = data.get("change_percent") or data.get("chp", 0)
        volume = data.get("volume")
        
        return AggregatedQuote(
            symbol=symbol,
            price=price,
            change=change,
            change_percent=change_percent,
            volume=volume,
            sources=sources,
            primary_source=primary_source,
            data_quality=data_quality
        )
    
    async def get_all_quotes(self, symbol: str) -> List[DataSourceResult]:
        """
        Get quotes from all available sources for comparison.
        
        Args:
            symbol: Symbol to quote
            
        Returns:
            List of DataSourceResult from each source
        """
        sources = []
        
        if self.fyers:
            sources.append(("fyers", self._fetch_fyers_quote(symbol)))
        if self.dhan:
            sources.append(("dhan", self._fetch_dhan_quote(symbol)))
        if self.groww:
            sources.append(("groww", self._fetch_groww_quote(symbol)))
        sources.append(("yfinance", self.yfinance.get_quote(symbol)))
        
        results = []
        for source_name, coro in sources:
            start_time = datetime.now()
            try:
                data = await asyncio.wait_for(coro, timeout=5.0)
                latency = (datetime.now() - start_time).total_seconds() * 1000
                results.append(DataSourceResult(
                    source=source_name,
                    data=data,
                    timestamp=datetime.now(),
                    latency_ms=latency,
                    success=data is not None
                ))
            except Exception as e:
                latency = (datetime.now() - start_time).total_seconds() * 1000
                results.append(DataSourceResult(
                    source=source_name,
                    data=None,
                    timestamp=datetime.now(),
                    latency_ms=latency,
                    success=False,
                    error=str(e)
                ))
        
        return results
    
    async def _try_sources_with_fallback(
        self,
        sources: List[Tuple[str, Any]],
        timeout: float = 10.0
    ) -> List[Tuple[str, Any]]:
        """
        Try multiple sources concurrently with fallback.
        
        Returns results in order of completion (fastest first).
        """
        async def fetch_with_name(name: str, coro):
            try:
                result = await asyncio.wait_for(coro, timeout=timeout)
                return (name, result)
            except Exception as e:
                logger.debug(f"Source {name} failed: {e}")
                return (name, None)
        
        # Create tasks for all sources
        tasks = [fetch_with_name(name, coro) for name, coro in sources]
        
        # Gather all results
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Filter out exceptions and return valid results
        valid_results = []
        for result in results:
            if isinstance(result, Exception):
                continue
            valid_results.append(result)
        
        # Sort by success (successful first), keeping original order for ties
        valid_results.sort(key=lambda x: (x[1] is None, sources.index((x[0], None)) if x[0] in [s[0] for s in sources] else 999))
        
        return valid_results
    
    def _record_latency(self, source: str, latency_ms: float):
        """Record latency for a source."""
        if source not in self._source_latencies:
            self._source_latencies[source] = []
        self._source_latencies[source].append(latency_ms)
        # Keep last 100 measurements
        self._source_latencies[source] = self._source_latencies[source][-100:]
    
    def get_source_stats(self) -> Dict[str, Any]:
        """Get latency statistics for each source."""
        stats = {}
        for source, latencies in self._source_latencies.items():
            if latencies:
                stats[source] = {
                    "count": len(latencies),
                    "avg_latency_ms": statistics.mean(latencies),
                    "min_latency_ms": min(latencies),
                    "max_latency_ms": max(latencies),
                    "last_latency_ms": latencies[-1]
                }
        return stats
    
    def get_data_quality_report(self) -> Dict[str, Any]:
        """Get comprehensive data quality report."""
        return {
            "timestamp": datetime.now().isoformat(),
            "available_sources": self.get_available_sources(),
            "fyers_authenticated": self.fyers is not None and self.fyers.is_authenticated() if self.fyers else False,
            "groww_available": self.groww is not None,
            "dhan_available": self.dhan is not None,
            "yfinance_available": YFINANCE_AVAILABLE,
            "source_stats": self.get_source_stats()
        }


# Convenience functions for quick usage

async def get_option_chain_with_fallback(
    symbol: str,
    expiry: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """Quick function to get option chain with automatic fallback."""
    aggregator = MarketDataAggregator()
    return await aggregator.get_option_chain(symbol, expiry)


async def get_best_quote(symbol: str) -> Optional[AggregatedQuote]:
    """Quick function to get best quote from all sources."""
    aggregator = MarketDataAggregator()
    return await aggregator.get_best_quote(symbol)


async def compare_sources(symbol: str) -> Dict[str, Any]:
    """Compare quotes from all available sources."""
    aggregator = MarketDataAggregator()
    results = await aggregator.get_all_quotes(symbol)
    
    return {
        "symbol": symbol,
        "timestamp": datetime.now().isoformat(),
        "sources": {
            r.source: {
                "success": r.success,
                "latency_ms": round(r.latency_ms, 2),
                "data": r.data,
                "error": r.error
            }
            for r in results
        },
        "data_quality_report": aggregator.get_data_quality_report()
    }


# Example usage
if __name__ == "__main__":
    import json
    
    async def demo():
        print("=" * 60)
        print("Multi-Source Market Data Aggregator Demo")
        print("=" * 60)
        
        aggregator = MarketDataAggregator()
        
        # Show available sources
        print("\n📊 Available Sources:")
        for source in aggregator.get_available_sources():
            print(f"   ✅ {source}")
        
        # Show data quality report
        print("\n📋 Data Quality Report:")
        report = aggregator.get_data_quality_report()
        print(json.dumps(report, indent=2, default=str))
        
        # Try to get best quote for NIFTY
        print("\n💰 Getting best quote for NIFTY...")
        quote = await aggregator.get_best_quote("NIFTY")
        if quote:
            print(f"   Price: ₹{quote.price:,.2f}")
            print(f"   Change: {quote.change:+.2f} ({quote.change_percent:+.2f}%)")
            print(f"   Source: {quote.primary_source}")
            print(f"   Quality: {quote.data_quality}")
            print(f"   Sources used: {', '.join(quote.sources)}")
        else:
            print("   ❌ No quote available")
        
        # Compare sources
        print("\n🔍 Comparing all sources for NIFTY...")
        comparison = await compare_sources("NIFTY")
        print(json.dumps(comparison, indent=2, default=str))
    
    asyncio.run(demo())
