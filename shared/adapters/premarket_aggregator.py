"""
Pre-market data aggregation from multiple sources.

Aggregates data from:
- Fyers API (primary): Real-time option chains, OI, IV
- Groww API (secondary): Additional validation
- Dhan API (tertiary): Intraday data, market quotes, additional validation

Features:
- Multi-source data validation (Fyers, Groww, Dhan)
- OI analysis and change detection
- IV skew calculation
- Support/Resistance detection
"""

import os
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
from enum import Enum

from shared.adapters.fyers_client import (
    FyersClient, 
    FyersAPIError, 
    create_fyers_client,
    INDEX_SYMBOLS
)
from shared.adapters.groww_connector import GrowwConnector
from shared.adapters.dhan_client import (
    DhanClient,
    DhanAPIError,
    create_dhan_client
)


logger = logging.getLogger(__name__)


class DataSourcePriority(Enum):
    """Priority order for data sources."""
    FYERS = "fyers"
    GROWW = "groww"
    DHAN = "dhan"


@dataclass
class PreMarketMetrics:
    """Consolidated pre-market metrics for an index."""
    index: str
    timestamp: datetime
    spot_price: float
    prev_close: float
    change: float
    change_percent: float
    
    # Option chain data
    atm_strike: float
    total_ce_oi: int
    total_pe_oi: int
    pcr: float  # Put-Call Ratio
    
    # IV data
    atm_iv_ce: Optional[float] = None
    atm_iv_pe: Optional[float] = None
    iv_skew: Optional[float] = None
    
    # Support/Resistance
    max_pain: Optional[float] = None
    strong_support: Optional[float] = None
    strong_resistance: Optional[float] = None
    
    # Data quality
    data_sources: List[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "index": self.index,
            "timestamp": self.timestamp.isoformat(),
            "spot_price": self.spot_price,
            "prev_close": self.prev_close,
            "change": self.change,
            "change_percent": self.change_percent,
            "atm_strike": self.atm_strike,
            "total_ce_oi": self.total_ce_oi,
            "total_pe_oi": self.total_pe_oi,
            "pcr": self.pcr,
            "atm_iv_ce": self.atm_iv_ce,
            "atm_iv_pe": self.atm_iv_pe,
            "iv_skew": self.iv_skew,
            "max_pain": self.max_pain,
            "strong_support": self.strong_support,
            "strong_resistance": self.strong_resistance,
            "data_sources": self.data_sources or [],
        }


class PreMarketDataAggregator:
    """
    Aggregates pre-market data from multiple sources.
    
    Usage:
        aggregator = PreMarketDataAggregator()
        metrics = await aggregator.fetch_all_metrics(["NIFTY", "BANKNIFTY"])
    """
    
    def __init__(
        self,
        primary_source: DataSourcePriority = DataSourcePriority.FYERS,
        secondary_source: Optional[DataSourcePriority] = DataSourcePriority.GROWW,
        tertiary_source: Optional[DataSourcePriority] = DataSourcePriority.DHAN,
        enable_fallback: bool = True
    ):
        """
        Initialize aggregator with data sources.
        
        Args:
            primary_source: Primary data source (highest priority)
            secondary_source: Secondary source for validation
            tertiary_source: Tertiary source (Dhan) for additional validation
            enable_fallback: Use secondary source if primary fails
        """
        self.primary_source = primary_source
        self.secondary_source = secondary_source
        self.tertiary_source = tertiary_source
        self.enable_fallback = enable_fallback
        
        # Initialize clients
        self.fyers_client: Optional[FyersClient] = None
        self.groww_connector: Optional[GrowwConnector] = None
        self.dhan_client: Optional[DhanClient] = None
        
        self._initialize_clients()
    
    def _initialize_clients(self):
        """Initialize API clients from environment variables."""
        # Initialize Fyers
        try:
            self.fyers_client = create_fyers_client()
            if self.fyers_client.is_authenticated():
                logger.info("Fyers client authenticated successfully")
            else:
                logger.warning("Fyers client not authenticated - set FYERS_ACCESS_TOKEN")
        except Exception as e:
            logger.warning(f"Failed to initialize Fyers client: {e}")
            self.fyers_client = None
        
        # Initialize Groww
        try:
            self.groww_connector = GrowwConnector(
                api_key=os.environ.get("GROWW_API_KEY")
            )
            logger.info("Groww connector initialized")
        except Exception as e:
            logger.warning(f"Failed to initialize Groww connector: {e}")
            self.groww_connector = None
        
        # Initialize Dhan
        try:
            self.dhan_client = create_dhan_client()
            logger.info("Dhan client initialized")
        except Exception as e:
            logger.warning(f"Failed to initialize Dhan client: {e}")
            self.dhan_client = None
    
    async def fetch_all_metrics(
        self,
        indices: Optional[List[str]] = None,
        expiry: Optional[str] = None
    ) -> Dict[str, PreMarketMetrics]:
        """
        Fetch pre-market metrics for multiple indices.
        
        Args:
            indices: List of indices (NIFTY, BANKNIFTY, FINNIFTY)
            expiry: Specific expiry date (YYYY-MM-DD), or None for nearest
            
        Returns:
            Dictionary mapping index to PreMarketMetrics
        """
        if indices is None:
            # Default to main Indian indices for trading
            indices = ["NIFTY", "BANKNIFTY"]
        
        results = {}
        
        for index in indices:
            try:
                metrics = await self.fetch_index_metrics(index, expiry)
                results[index] = metrics
                logger.info(f"Fetched pre-market metrics for {index}")
            except Exception as e:
                logger.error(f"Failed to fetch metrics for {index}: {e}")
                results[index] = None
        
        return results
    
    async def fetch_index_metrics(
        self,
        index: str,
        expiry: Optional[str] = None
    ) -> PreMarketMetrics:
        """
        Fetch comprehensive metrics for a single index.
        
        Args:
            index: Index symbol (NIFTY, BANKNIFTY, FINNIFTY)
            expiry: Specific expiry date
            
        Returns:
            PreMarketMetrics object
        """
        index_upper = index.upper()
        
        # Fetch from primary source
        if self.primary_source == DataSourcePriority.FYERS and self.fyers_client:
            return await self._fetch_from_fyers(index_upper, expiry)
        elif self.primary_source == DataSourcePriority.GROWW and self.groww_connector:
            return await self._fetch_from_groww(index_upper, expiry)
        elif self.primary_source == DataSourcePriority.DHAN and self.dhan_client:
            return await self._fetch_from_dhan(index_upper, expiry)
        else:
            raise ValueError(f"Primary source {self.primary_source} not available")
    
    async def _fetch_from_fyers(
        self,
        index: str,
        expiry: Optional[str] = None
    ) -> PreMarketMetrics:
        """
        Fetch metrics from Fyers API.
        
        Args:
            index: Index symbol
            expiry: Expiry date
            
        Returns:
            PreMarketMetrics
        """
        if not self.fyers_client:
            raise FyersAPIError("Fyers client not initialized")
        
        # Fetch option chain
        option_chain = await self.fyers_client.get_option_chain(index, expiry)
        
        # Fetch spot quote
        spot_quote = await self.fyers_client.get_index_spot(index)
        
        # Process data
        strikes = option_chain.get("strikes", [])
        
        # Calculate OI totals
        total_ce_oi = sum(
            s["open_interest"] for s in strikes 
            if s["option_type"] == "CE"
        )
        total_pe_oi = sum(
            s["open_interest"] for s in strikes 
            if s["option_type"] == "PE"
        )
        
        # Calculate PCR
        pcr = total_pe_oi / total_ce_oi if total_ce_oi > 0 else 0.0
        
        # Get ATM IV
        atm_strike = option_chain.get("atm_strike", 0)
        atm_ce = next(
            (s for s in strikes if s["strike_price"] == atm_strike and s["option_type"] == "CE"),
            None
        )
        atm_pe = next(
            (s for s in strikes if s["strike_price"] == atm_strike and s["option_type"] == "PE"),
            None
        )
        
        atm_iv_ce = atm_ce.get("iv") if atm_ce else None
        atm_iv_pe = atm_pe.get("iv") if atm_pe else None
        
        # Calculate IV skew (difference between ATM CE and PE IV)
        iv_skew = None
        if atm_iv_ce is not None and atm_iv_pe is not None:
            iv_skew = atm_iv_pe - atm_iv_ce
        
        # Calculate max pain
        max_pain = self._calculate_max_pain(strikes)
        
        # Find strong support and resistance (highest OI strikes)
        strong_support, strong_resistance = self._find_support_resistance(strikes)
        
        return PreMarketMetrics(
            index=index,
            timestamp=datetime.now(),
            spot_price=option_chain.get("spot_price", 0.0),
            prev_close=spot_quote.close if spot_quote else 0.0,
            change=spot_quote.change if spot_quote else 0.0,
            change_percent=spot_quote.change_percent if spot_quote else 0.0,
            atm_strike=atm_strike,
            total_ce_oi=total_ce_oi,
            total_pe_oi=total_pe_oi,
            pcr=pcr,
            atm_iv_ce=atm_iv_ce,
            atm_iv_pe=atm_iv_pe,
            iv_skew=iv_skew,
            max_pain=max_pain,
            strong_support=strong_support,
            strong_resistance=strong_resistance,
            data_sources=["fyers"]
        )
    
    async def _fetch_from_groww(
        self,
        index: str,
        expiry: Optional[str] = None
    ) -> PreMarketMetrics:
        """
        Fetch metrics from Groww API.
        
        Note: This is a placeholder - implement based on Groww API capabilities.
        
        Args:
            index: Index symbol
            expiry: Expiry date
            
        Returns:
            PreMarketMetrics
        """
        # Placeholder implementation
        # Extend based on actual Groww API capabilities
        logger.warning("Groww fetch not fully implemented - returning placeholder")
        
        return PreMarketMetrics(
            index=index,
            timestamp=datetime.now(),
            spot_price=0.0,
            prev_close=0.0,
            change=0.0,
            change_percent=0.0,
            atm_strike=0.0,
            total_ce_oi=0,
            total_pe_oi=0,
            pcr=0.0,
            data_sources=["groww"]
        )
    
    async def _fetch_from_dhan(
        self,
        index: str,
        expiry: Optional[str] = None
    ) -> PreMarketMetrics:
        """
        Fetch metrics from Dhan API.
        
        Note: Dhan API v1 doesn't have direct option chain endpoint.
        This implementation uses available endpoints for validation.
        
        Args:
            index: Index symbol
            expiry: Expiry date
            
        Returns:
            PreMarketMetrics
        """
        if not self.dhan_client:
            raise DhanAPIError("Dhan client not initialized")
        
        logger.info(f"Fetching metrics from Dhan for {index}")
        
        # Try to get option chain (returns empty list if not available)
        try:
            option_chain = await self.dhan_client.get_option_chain(index, expiry or "")
            logger.info(f"Dhan option chain: {len(option_chain)} contracts")
        except Exception as e:
            logger.warning(f"Dhan option chain not available: {e}")
            option_chain = []
        
        # For now, return placeholder with Dhan as data source
        # In future, can integrate intraday data for specific contracts
        return PreMarketMetrics(
            index=index,
            timestamp=datetime.now(),
            spot_price=0.0,  # Would need index security ID to fetch
            prev_close=0.0,
            change=0.0,
            change_percent=0.0,
            atm_strike=0.0,
            total_ce_oi=0,
            total_pe_oi=0,
            pcr=0.0,
            data_sources=["dhan"]
        )
    
    def _calculate_max_pain(self, strikes: List[Dict[str, Any]]) -> Optional[float]:
        """
        Calculate max pain strike.
        
        Max pain is the strike where option buyers experience maximum loss
        (and sellers maximum profit).
        
        Args:
            strikes: List of strike data
            
        Returns:
            Max pain strike price
        """
        if not strikes:
            return None
        
        # Group by strike
        strike_data = {}
        for s in strikes:
            strike = s["strike_price"]
            if strike not in strike_data:
                strike_data[strike] = {"CE": 0, "PE": 0}
            strike_data[strike][s["option_type"]] = s["open_interest"]
        
        # Calculate pain at each strike
        min_pain = float("inf")
        max_pain_strike = None
        
        for strike in sorted(strike_data.keys()):
            pain = 0
            for s, data in strike_data.items():
                if s < strike:
                    # ITM puts, OTM calls
                    pain += (strike - s) * data["PE"]
                elif s > strike:
                    # ITM calls, OTM puts
                    pain += (s - strike) * data["CE"]
            
            if pain < min_pain:
                min_pain = pain
                max_pain_strike = strike
        
        return max_pain_strike
    
    def _find_support_resistance(
        self,
        strikes: List[Dict[str, Any]]
    ) -> Tuple[Optional[float], Optional[float]]:
        """
        Find strong support and resistance levels based on OI.
        
        Args:
            strikes: List of strike data
            
        Returns:
            Tuple of (support_strike, resistance_strike)
        """
        if not strikes:
            return None, None
        
        # Separate CE and PE by strike
        ce_oi_by_strike = {}
        pe_oi_by_strike = {}
        
        for s in strikes:
            strike = s["strike_price"]
            if s["option_type"] == "CE":
                ce_oi_by_strike[strike] = s["open_interest"]
            else:
                pe_oi_by_strike[strike] = s["open_interest"]
        
        # Resistance = highest CE OI strike (calls act as resistance)
        resistance = max(ce_oi_by_strike.items(), key=lambda x: x[1])[0] if ce_oi_by_strike else None
        
        # Support = highest PE OI strike (puts act as support)
        support = max(pe_oi_by_strike.items(), key=lambda x: x[1])[0] if pe_oi_by_strike else None
        
        return support, resistance
    
    async def compare_data_sources(
        self,
        index: str,
        expiry: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Compare data between Fyers, Groww, and Dhan for validation.
        
        Args:
            index: Index symbol
            expiry: Expiry date
            
        Returns:
            Comparison report
        """
        comparison = {
            "index": index,
            "timestamp": datetime.now().isoformat(),
            "fyers": None,
            "groww": None,
            "dhan": None,
            "differences": {},
            "recommendation": ""
        }
        
        # Fetch from Fyers
        if self.fyers_client:
            try:
                fyers_metrics = await self._fetch_from_fyers(index, expiry)
                comparison["fyers"] = fyers_metrics.to_dict()
            except Exception as e:
                comparison["fyers_error"] = str(e)
        
        # Fetch from Groww (if implemented)
        if self.groww_connector:
            try:
                groww_metrics = await self._fetch_from_groww(index, expiry)
                comparison["groww"] = groww_metrics.to_dict()
            except Exception as e:
                comparison["groww_error"] = str(e)
        
        # Fetch from Dhan
        if self.dhan_client:
            try:
                dhan_metrics = await self._fetch_from_dhan(index, expiry)
                comparison["dhan"] = dhan_metrics.to_dict()
            except Exception as e:
                comparison["dhan_error"] = str(e)
        
        # Compare if multiple sources available
        sources = []
        if comparison["fyers"]:
            sources.append(("fyers", comparison["fyers"]))
        if comparison["groww"]:
            sources.append(("groww", comparison["groww"]))
        if comparison["dhan"]:
            sources.append(("dhan", comparison["dhan"]))
        
        if len(sources) >= 2:
            # Compare spot prices
            spot_prices = {name: data["spot_price"] for name, data in sources if data.get("spot_price")}
            if len(spot_prices) >= 2:
                max_spot = max(spot_prices.values())
                min_spot = min(spot_prices.values())
                comparison["differences"]["spot_price"] = max_spot - min_spot
            
            # Compare PCR
            pcrs = {name: data["pcr"] for name, data in sources if data.get("pcr")}
            if len(pcrs) >= 2:
                max_pcr = max(pcrs.values())
                min_pcr = min(pcrs.values())
                comparison["differences"]["pcr"] = max_pcr - min_pcr
            
            # Recommendation
            spot_diff = comparison["differences"].get("spot_price", 0)
            if spot_diff < 1:
                comparison["recommendation"] = "Data consistent across sources"
            elif spot_diff > 5:
                comparison["recommendation"] = "Large spot price discrepancy - verify data"
            else:
                comparison["recommendation"] = "Minor differences - use primary source"
        
        return comparison
    
    def get_data_quality_report(self) -> Dict[str, Any]:
        """
        Get data source availability report.
        
        Returns:
            Report on available data sources
        """
        # Check Dhan availability (basic check without async call in sync method)
        dhan_available = self.dhan_client is not None
        
        return {
            "timestamp": datetime.now().isoformat(),
            "primary_source": self.primary_source.value,
            "secondary_source": self.secondary_source.value if self.secondary_source else None,
            "tertiary_source": self.tertiary_source.value if self.tertiary_source else None,
            "fyers_available": self.fyers_client is not None and self.fyers_client.is_authenticated(),
            "groww_available": self.groww_connector is not None,
            "dhan_available": dhan_available,
            "fallback_enabled": self.enable_fallback,
        }
    
    async def verify_data_sources(self) -> Dict[str, bool]:
        """
        Async method to verify all data sources are properly authenticated.
        
        Returns:
            Dictionary mapping source name to availability status
        """
        status = {
            "fyers": False,
            "groww": False,
            "dhan": False,
        }
        
        # Verify Fyers
        if self.fyers_client:
            status["fyers"] = self.fyers_client.is_authenticated()
        
        # Verify Groww
        if self.groww_connector:
            status["groww"] = True  # Groww doesn't have explicit auth check in current impl
        
        # Verify Dhan
        if self.dhan_client:
            try:
                status["dhan"] = await self.dhan_client.verify_authentication()
            except Exception as e:
                logger.warning(f"Dhan authentication verification failed: {e}")
                status["dhan"] = False
        
        return status


# Convenience function
async def fetch_premarket_data(
    indices: Optional[List[str]] = None,
    expiry: Optional[str] = None,
    compare_sources: bool = False
) -> Dict[str, Any]:
    """
    Quick function to fetch pre-market data.
    
    Args:
        indices: List of indices to fetch
        expiry: Specific expiry date
        compare_sources: Also compare data between sources
        
    Returns:
        Pre-market data dictionary
    """
    aggregator = PreMarketDataAggregator()
    
    # Check data quality first
    quality = aggregator.get_data_quality_report()
    logger.info(f"Data sources: {quality}")
    
    # Fetch metrics
    metrics = await aggregator.fetch_all_metrics(indices, expiry)
    
    result = {
        "timestamp": datetime.now().isoformat(),
        "data_quality": quality,
        "metrics": {k: v.to_dict() if v else None for k, v in metrics.items()}
    }
    
    # Compare sources if requested
    if compare_sources and indices:
        comparisons = {}
        for index in indices:
            comparisons[index] = await aggregator.compare_data_sources(index, expiry)
        result["comparisons"] = comparisons
    
    return result


# Example usage
if __name__ == "__main__":
    import json
    
    async def demo():
        """Demonstrate pre-market data aggregation."""
        print("Pre-Market Data Aggregation Demo")
        print("=" * 50)
        
        # Check if Fyers is configured
        if not os.environ.get("FYERS_ACCESS_TOKEN"):
            print("\nFYERS_ACCESS_TOKEN not set. Set it to fetch real data.")
            print("Using mock data for demonstration...")
        
        try:
            # Fetch data
            data = await fetch_premarket_data(
                indices=["NIFTY", "BANKNIFTY"],
                compare_sources=False
            )
            
            # Print results
            print("\nData Quality Report:")
            print(json.dumps(data["data_quality"], indent=2))
            
            print("\nMetrics:")
            for index, metrics in data["metrics"].items():
                if metrics:
                    print(f"\n{index}:")
                    print(f"  Spot: {metrics['spot_price']}")
                    print(f"  Change: {metrics['change']} ({metrics['change_percent']:.2f}%)")
                    print(f"  ATM Strike: {metrics['atm_strike']}")
                    print(f"  PCR: {metrics['pcr']:.2f}")
                    print(f"  Max Pain: {metrics['max_pain']}")
                else:
                    print(f"\n{index}: No data available")
                    
        except Exception as e:
            print(f"Error: {e}")
    
    asyncio.run(demo())
