"""
Global Market Symbols Configuration for Pre-market Research

Tracks symbols from India, US, and European markets for comprehensive
pre-market analysis and cross-market correlation studies.
"""

from typing import Dict, List, Optional
from dataclasses import dataclass
from enum import Enum


class MarketRegion(Enum):
    """Market regions for categorization."""
    INDIA = "india"
    US = "us"
    EUROPE = "europe"
    ASIA = "asia"


class AssetClass(Enum):
    """Asset classes."""
    INDEX = "index"
    STOCK = "stock"
    ETF = "etf"
    FUTURES = "futures"


@dataclass
class SymbolConfig:
    """Configuration for a tracked symbol."""
    symbol: str  # yfinance symbol
    name: str
    region: MarketRegion
    asset_class: AssetClass
    currency: str
    exchange: str
    sector: str = ""  # For stocks
    priority: int = 1  # 1 = high, 2 = medium, 3 = low
    
    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "name": self.name,
            "region": self.region.value,
            "asset_class": self.asset_class.value,
            "currency": self.currency,
            "exchange": self.exchange,
            "sector": self.sector,
            "priority": self.priority,
        }


# =============================================================================
# INDIA MARKETS (NSE/BSE)
# =============================================================================

INDIA_INDICES = [
    SymbolConfig("^NSEI", "NIFTY 50", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=1),
    SymbolConfig("^NSEBANK", "NIFTY Bank", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=1),
    SymbolConfig("^CNXIT", "NIFTY IT", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=1),
    SymbolConfig("^CNXPHARMA", "NIFTY Pharma", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=2),
    SymbolConfig("^CNXAUTO", "NIFTY Auto", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=2),
    SymbolConfig("^CNXFMCG", "NIFTY FMCG", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=2),
    SymbolConfig("^CNXENERGY", "NIFTY Energy", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=2),
    SymbolConfig("^CNXMETAL", "NIFTY Metal", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=2),
    SymbolConfig("^CNXREALTY", "NIFTY Realty", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=3),
    SymbolConfig("^CNXPSUBANK", "NIFTY PSU Bank", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=2),
    SymbolConfig("^CNXINFRA", "NIFTY Infra", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=3),
    SymbolConfig("^CNXCOMMO", "NIFTY Commodities", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=3),
    SymbolConfig("^CNXMEDIA", "NIFTY Media", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=3),
    SymbolConfig("INDIAVIX.NS", "India VIX", MarketRegion.INDIA, AssetClass.INDEX, "INR", "NSE", priority=1),
    SymbolConfig("^BSESN", "SENSEX", MarketRegion.INDIA, AssetClass.INDEX, "INR", "BSE", priority=1),
]

INDIA_STOCKS = [
    # Large Cap - Banking & Financials
    SymbolConfig("RELIANCE.NS", "Reliance Industries", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Energy/Oil", priority=1),
    SymbolConfig("TCS.NS", "Tata Consultancy", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "IT", priority=1),
    SymbolConfig("HDFCBANK.NS", "HDFC Bank", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Banking", priority=1),
    SymbolConfig("ICICIBANK.NS", "ICICI Bank", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Banking", priority=1),
    SymbolConfig("SBIN.NS", "State Bank of India", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Banking", priority=1),
    SymbolConfig("KOTAKBANK.NS", "Kotak Mahindra Bank", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Banking", priority=1),
    SymbolConfig("AXISBANK.NS", "Axis Bank", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Banking", priority=1),
    SymbolConfig("BAJFINANCE.NS", "Bajaj Finance", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "NBFC", priority=1),
    
    # IT & Technology
    SymbolConfig("INFY.NS", "Infosys", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "IT", priority=1),
    SymbolConfig("WIPRO.NS", "Wipro", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "IT", priority=2),
    SymbolConfig("HCLTECH.NS", "HCL Technologies", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "IT", priority=2),
    SymbolConfig("TECHM.NS", "Tech Mahindra", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "IT", priority=2),
    
    # Energy
    SymbolConfig("ONGC.NS", "ONGC", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Energy", priority=2),
    SymbolConfig("NTPC.NS", "NTPC", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Power", priority=2),
    SymbolConfig("POWERGRID.NS", "Power Grid", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Power", priority=2),
    SymbolConfig("COALINDIA.NS", "Coal India", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Mining", priority=2),
    
    # FMCG & Consumer
    SymbolConfig("HINDUNILVR.NS", "Hindustan Unilever", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "FMCG", priority=1),
    SymbolConfig("ITC.NS", "ITC", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "FMCG", priority=1),
    SymbolConfig("NESTLEIND.NS", "Nestle India", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "FMCG", priority=2),
    SymbolConfig("BRITANNIA.NS", "Britannia", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "FMCG", priority=2),
    SymbolConfig("TATACONSUM.NS", "Tata Consumer", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "FMCG", priority=2),
    
    # Auto
    SymbolConfig("TATAMOTORS.NS", "Tata Motors", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Auto", priority=1),
    SymbolConfig("MARUTI.NS", "Maruti Suzuki", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Auto", priority=1),
    SymbolConfig("M&M.NS", "Mahindra & Mahindra", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Auto", priority=1),
    SymbolConfig("HEROMOTOCO.NS", "Hero MotoCorp", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Auto", priority=2),
    
    # Pharma
    SymbolConfig("SUNPHARMA.NS", "Sun Pharma", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Pharma", priority=1),
    SymbolConfig("DRREDDY.NS", "Dr Reddy's", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Pharma", priority=2),
    SymbolConfig("CIPLA.NS", "Cipla", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Pharma", priority=2),
    
    # Metals
    SymbolConfig("TATASTEEL.NS", "Tata Steel", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Metals", priority=2),
    SymbolConfig("HINDALCO.NS", "Hindalco", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Metals", priority=2),
    SymbolConfig("JSWSTEEL.NS", "JSW Steel", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Metals", priority=2),
    
    # Telecom
    SymbolConfig("BHARTIARTL.NS", "Bharti Airtel", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Telecom", priority=1),
    
    # Infrastructure
    SymbolConfig("LT.NS", "Larsen & Toubro", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Infra", priority=1),
    SymbolConfig("ADANIENT.NS", "Adani Enterprises", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Conglomerate", priority=1),
    SymbolConfig("ADANIPORTS.NS", "Adani Ports", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Ports", priority=2),
    
    # Others
    SymbolConfig("ASIANPAINT.NS", "Asian Paints", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Paints", priority=1),
    SymbolConfig("ULTRACEMCO.NS", "UltraTech Cement", MarketRegion.INDIA, AssetClass.STOCK, "INR", "NSE", "Cement", priority=2),
]


# =============================================================================
# US MARKETS
# =============================================================================

US_INDICES = [
    SymbolConfig("^GSPC", "S&P 500", MarketRegion.US, AssetClass.INDEX, "USD", "NYSE", priority=1),
    SymbolConfig("^DJI", "Dow Jones", MarketRegion.US, AssetClass.INDEX, "USD", "NYSE", priority=1),
    SymbolConfig("^IXIC", "NASDAQ Composite", MarketRegion.US, AssetClass.INDEX, "USD", "NASDAQ", priority=1),
    SymbolConfig("^NDX", "NASDAQ 100", MarketRegion.US, AssetClass.INDEX, "USD", "NASDAQ", priority=1),
    SymbolConfig("^RUT", "Russell 2000", MarketRegion.US, AssetClass.INDEX, "USD", "NYSE", priority=2),
    SymbolConfig("^VIX", "VIX", MarketRegion.US, AssetClass.INDEX, "USD", "CBOE", priority=1),
]

US_STOCKS = [
    # Mega Cap Tech
    SymbolConfig("AAPL", "Apple", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=1),
    SymbolConfig("MSFT", "Microsoft", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=1),
    SymbolConfig("GOOGL", "Alphabet", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=1),
    SymbolConfig("AMZN", "Amazon", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=1),
    SymbolConfig("NVDA", "NVIDIA", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=1),
    SymbolConfig("META", "Meta Platforms", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=1),
    SymbolConfig("TSLA", "Tesla", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Auto", priority=1),
    SymbolConfig("AVGO", "Broadcom", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=1),
    
    # Financials
    SymbolConfig("JPM", "JPMorgan Chase", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Banking", priority=1),
    SymbolConfig("BAC", "Bank of America", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Banking", priority=1),
    SymbolConfig("WFC", "Wells Fargo", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Banking", priority=2),
    SymbolConfig("GS", "Goldman Sachs", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Banking", priority=2),
    SymbolConfig("MS", "Morgan Stanley", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Banking", priority=2),
    
    # Other Tech
    SymbolConfig("NFLX", "Netflix", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=1),
    SymbolConfig("AMD", "AMD", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=1),
    SymbolConfig("ORCL", "Oracle", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Technology", priority=1),
    SymbolConfig("CRM", "Salesforce", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Technology", priority=2),
    SymbolConfig("ADBE", "Adobe", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=2),
    SymbolConfig("INTC", "Intel", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=2),
    SymbolConfig("CSCO", "Cisco", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=2),
    
    # Healthcare
    SymbolConfig("LLY", "Eli Lilly", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Pharma", priority=1),
    SymbolConfig("JNJ", "Johnson & Johnson", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Healthcare", priority=1),
    SymbolConfig("UNH", "UnitedHealth", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Healthcare", priority=1),
    SymbolConfig("PFE", "Pfizer", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Pharma", priority=2),
    
    # Consumer
    SymbolConfig("WMT", "Walmart", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Retail", priority=1),
    SymbolConfig("COST", "Costco", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Retail", priority=1),
    SymbolConfig("PG", "Procter & Gamble", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "FMCG", priority=1),
    SymbolConfig("KO", "Coca-Cola", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Beverages", priority=1),
    SymbolConfig("PEP", "PepsiCo", MarketRegion.US, AssetClass.STOCK, "USD", "NASDAQ", "Beverages", priority=1),
    
    # Energy
    SymbolConfig("XOM", "Exxon Mobil", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Energy", priority=1),
    SymbolConfig("CVX", "Chevron", MarketRegion.US, AssetClass.STOCK, "USD", "NYSE", "Energy", priority=1),
]


# =============================================================================
# EUROPEAN MARKETS
# =============================================================================

EUROPE_INDICES = [
    SymbolConfig("^STOXX50E", "EURO STOXX 50", MarketRegion.EUROPE, AssetClass.INDEX, "EUR", "Euronext", priority=1),
    SymbolConfig("^FTSE", "FTSE 100", MarketRegion.EUROPE, AssetClass.INDEX, "GBP", "LSE", priority=1),
    SymbolConfig("^GDAXI", "DAX 40", MarketRegion.EUROPE, AssetClass.INDEX, "EUR", "Xetra", priority=1),
    SymbolConfig("^FCHI", "CAC 40", MarketRegion.EUROPE, AssetClass.INDEX, "EUR", "Euronext", priority=1),
    SymbolConfig("^IBEX", "IBEX 35", MarketRegion.EUROPE, AssetClass.INDEX, "EUR", "BME", priority=2),
    SymbolConfig("^SSMI", "SMI", MarketRegion.EUROPE, AssetClass.INDEX, "CHF", "SIX", priority=2),
]

EUROPE_STOCKS = [
    # UK
    SymbolConfig("AZN.L", "AstraZeneca", MarketRegion.EUROPE, AssetClass.STOCK, "GBP", "LSE", "Pharma", priority=1),
    SymbolConfig("SHEL.L", "Shell", MarketRegion.EUROPE, AssetClass.STOCK, "GBP", "LSE", "Energy", priority=1),
    SymbolConfig("ULVR.L", "Unilever", MarketRegion.EUROPE, AssetClass.STOCK, "GBP", "LSE", "FMCG", priority=1),
    SymbolConfig("HSBA.L", "HSBC", MarketRegion.EUROPE, AssetClass.STOCK, "GBP", "LSE", "Banking", priority=1),
    
    # Germany
    SymbolConfig("SAP.DE", "SAP", MarketRegion.EUROPE, AssetClass.STOCK, "EUR", "Xetra", "Technology", priority=1),
    SymbolConfig("SIE.DE", "Siemens", MarketRegion.EUROPE, AssetClass.STOCK, "EUR", "Xetra", "Industrials", priority=1),
    SymbolConfig("ALV.DE", "Allianz", MarketRegion.EUROPE, AssetClass.STOCK, "EUR", "Xetra", "Insurance", priority=1),
    SymbolConfig("AIR.DE", "Airbus", MarketRegion.EUROPE, AssetClass.STOCK, "EUR", "Xetra", "Aerospace", priority=1),
    
    # France
    SymbolConfig("MC.PA", "LVMH", MarketRegion.EUROPE, AssetClass.STOCK, "EUR", "Euronext", "Luxury", priority=1),
    SymbolConfig("OR.PA", "L'Oreal", MarketRegion.EUROPE, AssetClass.STOCK, "EUR", "Euronext", "FMCG", priority=1),
    SymbolConfig("TTE.PA", "TotalEnergies", MarketRegion.EUROPE, AssetClass.STOCK, "EUR", "Euronext", "Energy", priority=1),
    
    # Netherlands
    SymbolConfig("ASML.AS", "ASML", MarketRegion.EUROPE, AssetClass.STOCK, "EUR", "Euronext", "Technology", priority=1),
]


# =============================================================================
# ASIA PACIFIC (Ex-India)
# =============================================================================

ASIA_INDICES = [
    SymbolConfig("^N225", "Nikkei 225", MarketRegion.ASIA, AssetClass.INDEX, "JPY", "TSE", priority=1),
    SymbolConfig("^HSI", "Hang Seng", MarketRegion.ASIA, AssetClass.INDEX, "HKD", "HKEX", priority=1),
    SymbolConfig("^AXJO", "ASX 200", MarketRegion.ASIA, AssetClass.INDEX, "AUD", "ASX", priority=2),
    SymbolConfig("^KS11", "KOSPI", MarketRegion.ASIA, AssetClass.INDEX, "KRW", "KRX", priority=2),
    SymbolConfig("^STI", "Straits Times", MarketRegion.ASIA, AssetClass.INDEX, "SGD", "SGX", priority=2),
]

ASIA_STOCKS = [
    # Japan
    SymbolConfig("7203.T", "Toyota", MarketRegion.ASIA, AssetClass.STOCK, "JPY", "TSE", "Auto", priority=1),
    SymbolConfig("6758.T", "Sony", MarketRegion.ASIA, AssetClass.STOCK, "JPY", "TSE", "Technology", priority=1),
    SymbolConfig("8306.T", "Mitsubishi UFJ", MarketRegion.ASIA, AssetClass.STOCK, "JPY", "TSE", "Banking", priority=2),
    
    # Hong Kong
    SymbolConfig("9988.HK", "Alibaba", MarketRegion.ASIA, AssetClass.STOCK, "HKD", "HKEX", "Technology", priority=1),
    SymbolConfig("0700.HK", "Tencent", MarketRegion.ASIA, AssetClass.STOCK, "HKD", "HKEX", "Technology", priority=1),
    SymbolConfig("2318.HK", "Ping An", MarketRegion.ASIA, AssetClass.STOCK, "HKD", "HKEX", "Insurance", priority=2),
    
    # China ADRs (US listed but tracked for Asia exposure)
    SymbolConfig("BABA", "Alibaba (ADR)", MarketRegion.ASIA, AssetClass.STOCK, "USD", "NYSE", "Technology", priority=1),
    SymbolConfig("JD", "JD.com", MarketRegion.ASIA, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=2),
    SymbolConfig("PDD", "PDD Holdings", MarketRegion.ASIA, AssetClass.STOCK, "USD", "NASDAQ", "Technology", priority=2),
]


# =============================================================================
# COMBINED LISTS
# =============================================================================

ALL_SYMBOLS = (
    INDIA_INDICES + INDIA_STOCKS +
    US_INDICES + US_STOCKS +
    EUROPE_INDICES + EUROPE_STOCKS +
    ASIA_INDICES + ASIA_STOCKS
)

# Priority 1 symbols (high priority for pre-market research)
PRIORITY_1_SYMBOLS = [s for s in ALL_SYMBOLS if s.priority == 1]

# For trading (India indices and stocks only)
TRADING_SYMBOLS = INDIA_INDICES + INDIA_STOCKS

# Quick lookup dictionaries
SYMBOL_BY_TICKER = {s.symbol: s for s in ALL_SYMBOLS}
SYMBOLS_BY_REGION = {
    MarketRegion.INDIA: INDIA_INDICES + INDIA_STOCKS,
    MarketRegion.US: US_INDICES + US_STOCKS,
    MarketRegion.EUROPE: EUROPE_INDICES + EUROPE_STOCKS,
    MarketRegion.ASIA: ASIA_INDICES + ASIA_STOCKS,
}


def get_symbols_by_region(region: MarketRegion) -> List[SymbolConfig]:
    """Get all symbols for a specific region."""
    return SYMBOLS_BY_REGION.get(region, [])


def get_symbols_by_priority(min_priority: int = 1) -> List[SymbolConfig]:
    """Get symbols with priority level <= min_priority."""
    return [s for s in ALL_SYMBOLS if s.priority <= min_priority]


def get_premarket_research_symbols() -> List[str]:
    """
    Get symbol tickers for pre-market research.
    Returns high-priority symbols from all regions.
    """
    return [s.symbol for s in PRIORITY_1_SYMBOLS]


def get_trading_symbols() -> List[str]:
    """Get symbols available for trading (India markets)."""
    return [s.symbol for s in TRADING_SYMBOLS]


def get_symbol_info(symbol: str) -> Optional[SymbolConfig]:
    """Get configuration for a specific symbol."""
    return SYMBOL_BY_TICKER.get(symbol)


if __name__ == "__main__":
    # Print summary when run directly
    print("=" * 70)
    print("GLOBAL MARKET SYMBOLS CONFIGURATION")
    print("=" * 70)
    
    print(f"\n📊 TOTAL SYMBOLS: {len(ALL_SYMBOLS)}")
    print(f"  • India: {len(INDIA_INDICES) + len(INDIA_STOCKS)} ({len(INDIA_INDICES)} indices, {len(INDIA_STOCKS)} stocks)")
    print(f"  • US: {len(US_INDICES) + len(US_STOCKS)} ({len(US_INDICES)} indices, {len(US_STOCKS)} stocks)")
    print(f"  • Europe: {len(EUROPE_INDICES) + len(EUROPE_STOCKS)} ({len(EUROPE_INDICES)} indices, {len(EUROPE_STOCKS)} stocks)")
    print(f"  • Asia (ex-India): {len(ASIA_INDICES) + len(ASIA_STOCKS)} ({len(ASIA_INDICES)} indices, {len(ASIA_STOCKS)} stocks)")
    
    print(f"\n⭐ HIGH PRIORITY (Priority 1): {len(PRIORITY_1_SYMBOLS)} symbols")
    print(f"  • Pre-market research symbols: {len(get_premarket_research_symbols())}")
    print(f"  • Trading symbols (India): {len(get_trading_symbols())}")
    
    print("\n" + "=" * 70)
    print("SAMPLE SYMBOLS BY REGION")
    print("=" * 70)
    
    for region in MarketRegion:
        symbols = get_symbols_by_region(region)
        if symbols:
            print(f"\n{region.value.upper()} ({len(symbols)} symbols):")
            for s in symbols[:5]:  # Show first 5
                print(f"  • {s.symbol}: {s.name}")
            if len(symbols) > 5:
                print(f"  ... and {len(symbols) - 5} more")
