#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import date, datetime, timedelta, timezone

from dotenv import load_dotenv
import httpx
import yfinance as yf

# Load environment variables from .env file
load_dotenv()

from agents.drafting.service import DraftingService
from agents.orchestrator.service import OrchestratorService
from agents.perception.service import PerceptionService
from agents.translation.service import TranslationService
from agents.verification.service import VerificationService
from shared.adapters.in_memory import InMemoryMemoryStore
from shared.config import get_settings
from shared.contracts import (
    DraftingPlanRequest,
    OrchestratorDecisionRequest,
    PerceptionEvaluateRequest,
    PortfolioStatePayload,
    TranslationNarrateRequest,
    VerificationAuditRequest,
    WorkflowStartRequest,
)
from shared.messaging import InMemoryBus
from shared.option_tradability import run_contract_tradability_pass
from shared.runtime import get_llm_client, get_market_data_provider
from workflows.repository import InMemoryWorkflowRepository, SQLWorkflowRepository


def next_thursday_list(count: int = 4) -> list[str]:
    expiries: list[str] = []
    today = date.today()
    for i in range(0, 90):
        d = today + timedelta(days=i)
        if d.weekday() == 3:
            expiries.append(d.isoformat())
            if len(expiries) >= count:
                break
    return expiries


async def fetch_groww_context() -> dict | None:
    """Fetch market context from Groww API for NIFTY, BANKNIFTY, and INDIAVIX.
    
    Returns structured context including:
    - Spot price, change, change_pct
    - IV (implied volatility) and IV percentile
    - PCR (put-call ratio)
    - Max pain, support/resistance levels
    - VIX data
    
    Returns None if Groww API is not available or fails.
    """
    from shared.adapters.groww_connector import GrowwConnector
    from shared.errors import ProviderError
    
    api_key = os.getenv('GROWW_API_KEY')
    access_token = os.getenv('GROWW_ACCESS_TOKEN', '')
    api_secret = os.getenv('GROWW_API_SECRET', '')
    totp = os.getenv('GROWW_TOTP', '')
    
    # Check if Groww credentials are configured
    has_groww_auth = bool(access_token or api_secret or totp)
    if not api_key or not has_groww_auth:
        print("[Groww] API credentials not configured, skipping Groww data fetch")
        return None
    
    try:
        # Initialize Groww connector
        groww = GrowwConnector(
            api_key=api_key,
            access_token=access_token,
            api_secret=api_secret,
            totp=totp,
            timeout_seconds=20,
            max_retries=2,
        )
        
        # Fetch data for NIFTY and BANKNIFTY
        symbols = ["NIFTY", "BANKNIFTY"]
        
        # Get next Thursday expiry for option chain data
        expiries = next_thursday_list(4)
        primary_expiry = expiries[0] if expiries else None
        
        print(f"[Groww] Fetching snapshot for {symbols} with expiry {primary_expiry}")
        snapshot = await asyncio.wait_for(
            groww.snapshot(symbols, expiry=primary_expiry),
            timeout=60
        )
        
        out: dict = {}
        
        for row in snapshot:
            symbol = row.get("symbol", "")
            quote = row.get("quote", {}) or {}
            option_chain = row.get("option_chain", {}) or {}
            
            # Extract quote data
            last_price = float(quote.get("last_price") or quote.get("ltp") or 0)
            close = float(quote.get("close") or quote.get("previous_close") or last_price)
            change = last_price - close if last_price and close else 0
            change_pct = (change / close * 100) if close else 0
            
            # Extract option chain metrics
            pcr = option_chain.get("pcr")
            if pcr is None:
                # Calculate PCR from strikes if available
                strikes = option_chain.get("strikes", {})
                if isinstance(strikes, dict):
                    total_ce_oi = sum(
                        float(s.get("call_oi", 0)) for s in strikes.values()
                        if isinstance(s, dict)
                    )
                    total_pe_oi = sum(
                        float(s.get("put_oi", 0)) for s in strikes.values()
                        if isinstance(s, dict)
                    )
                    pcr = total_pe_oi / total_ce_oi if total_ce_oi > 0 else 1.0
            
            # Extract IV
            implied_vol = float(quote.get("implied_volatility") or option_chain.get("implied_volatility") or 0)
            
            # Extract max pain if available
            max_pain = option_chain.get("max_pain")
            
            # Calculate support/resistance from option chain if available
            strikes_data = option_chain.get("strikes", {})
            support_resistance = {}
            if isinstance(strikes_data, dict) and strikes_data:
                # Find highest OI strikes for support (put) and resistance (call)
                put_strikes = []
                call_strikes = []
                for strike_price, strike_data in strikes_data.items():
                    if isinstance(strike_data, dict):
                        put_oi = float(strike_data.get("put_oi", 0))
                        call_oi = float(strike_data.get("call_oi", 0))
                        put_strikes.append((float(strike_price), put_oi))
                        call_strikes.append((float(strike_price), call_oi))
                
                # Sort by OI and get top 3
                put_strikes.sort(key=lambda x: x[1], reverse=True)
                call_strikes.sort(key=lambda x: x[1], reverse=True)
                
                support_resistance = {
                    "support_levels": [s[0] for s in put_strikes[:3]],
                    "resistance_levels": [s[0] for s in call_strikes[:3]],
                }
            
            out[symbol] = {
                "last_price": last_price,
                "close": close,
                "change": change,
                "change_pct": change_pct,
                "implied_volatility": implied_vol,
                "pcr": pcr,
                "max_pain": max_pain,
                "support_resistance": support_resistance,
                "expiry": primary_expiry,
            }
        
        # Fetch INDIAVIX separately via yfinance (Groww doesn't have India VIX)
        # Keep yfinance for VIX as fallback
        try:
            def fetch_vix():
                ticker = yf.Ticker("^INDIAVIX")
                daily = ticker.history(period="5d", interval="1d", auto_adjust=False)
                return daily
            
            vix_daily = await asyncio.to_thread(fetch_vix)
            if len(vix_daily) >= 2:
                vix_prior = vix_daily.iloc[-2]
                vix_latest = vix_daily.iloc[-1]
            else:
                vix_prior = vix_daily.iloc[-1]
                vix_latest = vix_daily.iloc[-1]
            
            out["INDIAVIX"] = {
                "last_price": float(vix_latest["Close"]),
                "close": float(vix_prior["Close"]),
                "change": float(vix_latest["Close"] - vix_prior["Close"]),
                "change_pct": float((vix_latest["Close"] - vix_prior["Close"]) / vix_prior["Close"] * 100) if vix_prior["Close"] else 0,
            }
        except Exception as e:
            print(f"[Groww] Failed to fetch VIX: {e}")
            out["INDIAVIX"] = {"last_price": 0, "close": 0, "change": 0, "change_pct": 0}
        
        print(f"[Groww] Successfully fetched market context: {list(out.keys())}")
        return out
        
    except ProviderError as e:
        print(f"[Groww] Provider error: {e}")
        return None
    except asyncio.TimeoutError:
        print("[Groww] Timeout fetching data")
        return None
    except Exception as e:
        print(f"[Groww] Unexpected error: {type(e).__name__}: {e}")
        return None


async def fetch_us_market_context() -> dict:
    """Fetch US market overnight data using yfinance.
    
    Covers:
    - SPX (S&P 500) via SPY ETF
    - NDX (Nasdaq 100) via QQQ ETF  
    - DJI (Dow Jones) via DIA ETF
    - VIX (Volatility Index)
    - Key stocks: AAPL, MSFT, TSLA, NVDA
    
    Returns:
        dict: US market context with close prices, changes, and sentiment indicators
    """
    import pandas as pd
    
    # Define tickers for US markets
    us_tickers = {
        # Index ETFs
        "SPY": "sp500_etf",
        "QQQ": "nasdaq_etf", 
        "DIA": "dow_etf",
        "^VIX": "vix",
        # Key stocks
        "AAPL": "aapl",
        "MSFT": "msft",
        "TSLA": "tsla",
        "NVDA": "nvda",
    }
    
    out: dict = {
        "indices": {},
        "key_stocks": {},
        "sentiment": {},
        "futures": {},
    }
    
    # Fetch index data
    for ticker, key in [("SPY", "sp500"), ("QQQ", "nasdaq"), ("DIA", "dow"), ("^VIX", "vix")]:
        try:
            def fetch_ticker_data(symbol):
                t = yf.Ticker(symbol)
                hist = t.history(period="5d", interval="1d", auto_adjust=False)
                info = t.info if hasattr(t, 'info') else {}
                return hist, info
            
            hist, info = await asyncio.to_thread(fetch_ticker_data, ticker)
            
            if len(hist) >= 2:
                prior = hist.iloc[-2]
                latest = hist.iloc[-1]
            else:
                prior = hist.iloc[-1]
                latest = hist.iloc[-1]
            
            change = float(latest["Close"] - prior["Close"])
            change_pct = float((change / prior["Close"]) * 100) if prior["Close"] else 0.0
            
            out["indices"][key] = {
                "symbol": ticker,
                "last_price": float(latest["Close"]),
                "prior_close": float(prior["Close"]),
                "change": change,
                "change_pct": change_pct,
                "volume": int(latest.get("Volume", 0)),
            }
        except Exception as e:
            print(f"[US Market] Failed to fetch {ticker}: {e}")
            out["indices"][key] = {"error": str(e)}
    
    # Fetch key stocks
    for ticker, key in [("AAPL", "apple"), ("MSFT", "microsoft"), ("TSLA", "tesla"), ("NVDA", "nvidia")]:
        try:
            def fetch_stock_data(symbol):
                t = yf.Ticker(symbol)
                hist = t.history(period="5d", interval="1d", auto_adjust=False)
                return hist
            
            hist = await asyncio.to_thread(fetch_stock_data, ticker)
            
            if len(hist) >= 2:
                prior = hist.iloc[-2]
                latest = hist.iloc[-1]
            else:
                prior = hist.iloc[-1]
                latest = hist.iloc[-1]
            
            change = float(latest["Close"] - prior["Close"])
            change_pct = float((change / prior["Close"]) * 100) if prior["Close"] else 0.0
            
            out["key_stocks"][key] = {
                "symbol": ticker,
                "last_price": float(latest["Close"]),
                "change_pct": change_pct,
                "change": change,
            }
        except Exception as e:
            print(f"[US Market] Failed to fetch {ticker}: {e}")
            out["key_stocks"][key] = {"error": str(e)}
    
    # Calculate sentiment indicators
    try:
        vix_level = out["indices"].get("vix", {}).get("last_price", 20)
        spx_change = out["indices"].get("sp500", {}).get("change_pct", 0)
        nasdaq_change = out["indices"].get("nasdaq", {}).get("change_pct", 0)
        
        # VIX sentiment
        if vix_level < 15:
            vix_sentiment = "complacent"
        elif vix_level < 20:
            vix_sentiment = "normal"
        elif vix_level < 25:
            vix_sentiment = "elevated"
        else:
            vix_sentiment = "fear"
        
        # Market direction sentiment
        if spx_change > 1.5:
            direction = "strong_bullish"
        elif spx_change > 0.5:
            direction = "bullish"
        elif spx_change < -1.5:
            direction = "strong_bearish"
        elif spx_change < -0.5:
            direction = "bearish"
        else:
            direction = "neutral"
        
        # Tech momentum (Nasdaq relative to SPX)
        tech_momentum = nasdaq_change - spx_change
        
        out["sentiment"] = {
            "vix_level": vix_level,
            "vix_sentiment": vix_sentiment,
            "direction": direction,
            "spx_change_pct": spx_change,
            "nasdaq_change_pct": nasdaq_change,
            "tech_momentum": tech_momentum,
        }
    except Exception as e:
        print(f"[US Market] Failed to calculate sentiment: {e}")
        out["sentiment"] = {"error": str(e)}
    
    # Fetch futures data (using E-mini S&P 500 futures as proxy)
    try:
        def fetch_futures():
            # E-mini S&P 500 futures (front month)
            es_ticker = yf.Ticker("ES=F")
            es_hist = es_ticker.history(period="2d", interval="1d", auto_adjust=False)
            
            # E-mini Nasdaq futures
            nq_ticker = yf.Ticker("NQ=F")
            nq_hist = nq_ticker.history(period="2d", interval="1d", auto_adjust=False)
            
            return es_hist, nq_hist
        
        es_hist, nq_hist = await asyncio.to_thread(fetch_futures)
        
        if len(es_hist) >= 1:
            out["futures"]["sp500_emini"] = {
                "last_price": float(es_hist.iloc[-1]["Close"]),
                "change_pct": float((es_hist.iloc[-1]["Close"] - es_hist.iloc[-1]["Open"]) / es_hist.iloc[-1]["Open"] * 100) if len(es_hist) >= 1 else 0,
            }
        if len(nq_hist) >= 1:
            out["futures"]["nasdaq_emini"] = {
                "last_price": float(nq_hist.iloc[-1]["Close"]),
                "change_pct": float((nq_hist.iloc[-1]["Close"] - nq_hist.iloc[-1]["Open"]) / nq_hist.iloc[-1]["Open"] * 100) if len(nq_hist) >= 1 else 0,
            }
    except Exception as e:
        print(f"[US Market] Failed to fetch futures: {e}")
    
    print(f"[US Market] Fetched context: indices={list(out['indices'].keys())}, stocks={list(out['key_stocks'].keys())}")
    return out


async def fetch_european_market_context() -> dict:
    """Fetch European market data using yfinance.
    
    Covers:
    - DAX (Germany) via EWG ETF and ^GDAXI
    - FTSE 100 (UK) via EWU ETF and ^FTSE
    - CAC 40 (France) via EWQ ETF and ^FCHI
    - STOXX 50 (Europe) via FEZ ETF
    - EUR/USD and GBP/USD currency pairs
    
    Returns:
        dict: European market context with close prices, changes, and currency impact
    """
    
    out: dict = {
        "indices": {},
        "currencies": {},
        "sentiment": {},
    }
    
    # Define tickers for European markets
    # Using ETFs as proxies for indices (more reliable for recent data)
    eu_tickers = {
        "EWG": ("dax", "Germany"),  # Germany ETF
        "EWU": ("ftse", "UK"),      # UK ETF
        "EWQ": ("cac", "France"),   # France ETF
        "FEZ": ("stoxx50", "Eurozone"),  # Euro Stoxx 50 ETF
    }
    
    # Fetch index data via ETFs
    for ticker, (key, country) in eu_tickers.items():
        try:
            def fetch_ticker_data(symbol):
                t = yf.Ticker(symbol)
                hist = t.history(period="5d", interval="1d", auto_adjust=False)
                return hist
            
            hist = await asyncio.to_thread(fetch_ticker_data, ticker)
            
            if len(hist) >= 2:
                prior = hist.iloc[-2]
                latest = hist.iloc[-1]
            else:
                prior = hist.iloc[-1]
                latest = hist.iloc[-1]
            
            change = float(latest["Close"] - prior["Close"])
            change_pct = float((change / prior["Close"]) * 100) if prior["Close"] else 0.0
            
            out["indices"][key] = {
                "symbol": ticker,
                "country": country,
                "last_price": float(latest["Close"]),
                "prior_close": float(prior["Close"]),
                "change": change,
                "change_pct": change_pct,
                "volume": int(latest.get("Volume", 0)),
            }
        except Exception as e:
            print(f"[EU Market] Failed to fetch {ticker}: {e}")
            out["indices"][key] = {"error": str(e), "country": country}
    
    # Try fetching actual indices as backup (may have delayed data)
    try:
        def fetch_indices():
            dax = yf.Ticker("^GDAXI").history(period="5d", interval="1d", auto_adjust=False)
            ftse = yf.Ticker("^FTSE").history(period="5d", interval="1d", auto_adjust=False)
            cac = yf.Ticker("^FCHI").history(period="5d", interval="1d", auto_adjust=False)
            return dax, ftse, cac
        
        dax_hist, ftse_hist, cac_hist = await asyncio.to_thread(fetch_indices)
        
        if len(dax_hist) >= 2 and "dax" in out["indices"]:
            out["indices"]["dax"]["index_value"] = float(dax_hist.iloc[-1]["Close"])
            out["indices"]["dax"]["index_change_pct"] = float((dax_hist.iloc[-1]["Close"] - dax_hist.iloc[-2]["Close"]) / dax_hist.iloc[-2]["Close"] * 100)
        
        if len(ftse_hist) >= 2 and "ftse" in out["indices"]:
            out["indices"]["ftse"]["index_value"] = float(ftse_hist.iloc[-1]["Close"])
            out["indices"]["ftse"]["index_change_pct"] = float((ftse_hist.iloc[-1]["Close"] - ftse_hist.iloc[-2]["Close"]) / ftse_hist.iloc[-2]["Close"] * 100)
        
        if len(cac_hist) >= 2 and "cac" in out["indices"]:
            out["indices"]["cac"]["index_value"] = float(cac_hist.iloc[-1]["Close"])
            out["indices"]["cac"]["index_change_pct"] = float((cac_hist.iloc[-1]["Close"] - cac_hist.iloc[-2]["Close"]) / cac_hist.iloc[-2]["Close"] * 100)
            
    except Exception as e:
        print(f"[EU Market] Failed to fetch index values: {e}")
    
    # Fetch currency pairs
    try:
        def fetch_currencies():
            eurusd = yf.Ticker("EURUSD=X").history(period="5d", interval="1d", auto_adjust=False)
            gbpusd = yf.Ticker("GBPUSD=X").history(period="5d", interval="1d", auto_adjust=False)
            return eurusd, gbpusd
        
        eur_hist, gbp_hist = await asyncio.to_thread(fetch_currencies)
        
        if len(eur_hist) >= 2:
            eur_change_pct = float((eur_hist.iloc[-1]["Close"] - eur_hist.iloc[-2]["Close"]) / eur_hist.iloc[-2]["Close"] * 100)
            out["currencies"]["eur_usd"] = {
                "rate": float(eur_hist.iloc[-1]["Close"]),
                "change_pct": eur_change_pct,
                "trend": "strengthening" if eur_change_pct > 0.1 else "weakening" if eur_change_pct < -0.1 else "stable",
            }
        
        if len(gbp_hist) >= 2:
            gbp_change_pct = float((gbp_hist.iloc[-1]["Close"] - gbp_hist.iloc[-2]["Close"]) / gbp_hist.iloc[-2]["Close"] * 100)
            out["currencies"]["gbp_usd"] = {
                "rate": float(gbp_hist.iloc[-1]["Close"]),
                "change_pct": gbp_change_pct,
                "trend": "strengthening" if gbp_change_pct > 0.1 else "weakening" if gbp_change_pct < -0.1 else "stable",
            }
    except Exception as e:
        print(f"[EU Market] Failed to fetch currencies: {e}")
    
    # Calculate European sentiment
    try:
        # Average change across major markets
        changes = []
        for idx in ["dax", "ftse", "cac", "stoxx50"]:
            if idx in out["indices"] and "change_pct" in out["indices"][idx]:
                changes.append(out["indices"][idx]["change_pct"])
        
        avg_change = sum(changes) / len(changes) if changes else 0
        
        if avg_change > 1.0:
            sentiment = "strong_bullish"
        elif avg_change > 0.3:
            sentiment = "bullish"
        elif avg_change < -1.0:
            sentiment = "strong_bearish"
        elif avg_change < -0.3:
            sentiment = "bearish"
        else:
            sentiment = "neutral"
        
        # Currency impact (stronger EUR/GBP can impact exporters)
        eur_trend = out["currencies"].get("eur_usd", {}).get("trend", "stable")
        gbp_trend = out["currencies"].get("gbp_usd", {}).get("trend", "stable")
        
        out["sentiment"] = {
            "average_change_pct": avg_change,
            "direction": sentiment,
            "euro_strength": eur_trend,
            "pound_strength": gbp_trend,
        }
    except Exception as e:
        print(f"[EU Market] Failed to calculate sentiment: {e}")
        out["sentiment"] = {"error": str(e)}
    
    print(f"[EU Market] Fetched context: indices={list(out['indices'].keys())}, currencies={list(out['currencies'].keys())}")
    return out


async def fetch_global_market_summary() -> dict:
    """Aggregate all global market data including US, Europe, and Asia.
    
    Returns:
        dict: Comprehensive global market context with correlation analysis
    """
    us_data = await fetch_us_market_context()
    europe_data = await fetch_european_market_context()
    
    # Calculate global correlations and overnight gap analysis
    global_sentiment = {
        "us": us_data.get("sentiment", {}),
        "europe": europe_data.get("sentiment", {}),
    }
    
    # Determine global market direction
    us_direction = us_data.get("sentiment", {}).get("direction", "neutral")
    eu_direction = europe_data.get("sentiment", {}).get("direction", "neutral")
    
    # Simple consensus logic
    bullish_signals = sum([
        1 if us_direction in ["bullish", "strong_bullish"] else 0,
        1 if eu_direction in ["bullish", "strong_bullish"] else 0,
    ])
    bearish_signals = sum([
        1 if us_direction in ["bearish", "strong_bearish"] else 0,
        1 if eu_direction in ["bearish", "strong_bearish"] else 0,
    ])
    
    if bullish_signals > bearish_signals:
        global_direction = "risk_on"
    elif bearish_signals > bullish_signals:
        global_direction = "risk_off"
    else:
        global_direction = "mixed"
    
    # Overnight gap risk assessment based on VIX
    vix_level = us_data.get("sentiment", {}).get("vix_level", 20)
    gap_risk = "high" if vix_level > 25 else "elevated" if vix_level > 20 else "normal"
    
    return {
        "us": us_data,
        "europe": europe_data,
        "global_sentiment": global_sentiment,
        "global_direction": global_direction,
        "overnight_gap_risk": gap_risk,
        "vix_level": vix_level,
    }


async def fetch_asia_market_context() -> dict:
    """Fetch Asian market data (placeholder for existing implementation)."""
    # This is a placeholder - the actual Asia context comes from the Indian market data
    # Could be extended to include Nikkei, Hang Seng, etc.
    return {
        "indices": {},
        "sentiment": {},
        "note": "Asia data integrated via Indian market context",
    }


async def fetch_yf_context() -> dict:
    mapping = {
        "NIFTY": "^NSEI",
        "BANKNIFTY": "^NSEBANK",
        "INDIAVIX": "^INDIAVIX",
    }
    out: dict = {}
    for label, sym in mapping.items():
        # Run synchronous yfinance in thread pool to avoid blocking
        def fetch_ticker_data(symbol):
            ticker = yf.Ticker(symbol)
            daily = ticker.history(period="10d", interval="1d", auto_adjust=False)
            intraday = ticker.history(period="5d", interval="5m", auto_adjust=False)
            return daily, intraday
        
        daily, intraday = await asyncio.to_thread(fetch_ticker_data, sym)
        
        prior = daily.iloc[-2] if len(daily) >= 2 else daily.iloc[-1]
        latest = daily.iloc[-1]
        latest_price = float(intraday["Close"].dropna().iloc[-1]) if not intraday.empty else float(latest["Close"])

        out[label] = {
            "prior_date": str(daily.index[-2].date() if len(daily) >= 2 else daily.index[-1].date()),
            "latest_date": str(daily.index[-1].date()),
            "prior_open": float(prior["Open"]),
            "prior_high": float(prior["High"]),
            "prior_low": float(prior["Low"]),
            "prior_close": float(prior["Close"]),
            "latest_close": float(latest["Close"]),
            "latest_price": latest_price,
            "latest_ts": str(intraday.index[-1]) if not intraday.empty else str(daily.index[-1]),
        }
    return out


async def first_populated_chain(provider, underlyings: list[str], expiries: list[str]) -> tuple[str, str, dict] | None:
    for underlying in underlyings:
        for expiry in expiries:
            try:
                chain = await provider.fetch_option_chain(underlying, expiry)
            except Exception:
                continue
            strikes = chain.get("strikes") if isinstance(chain, dict) else None
            if isinstance(strikes, dict) and len(strikes) > 0:
                return underlying, expiry, chain
            if isinstance(strikes, list) and len(strikes) > 0:
                return underlying, expiry, chain
    return None


async def _fetch_nse_pcr() -> float | None:
    """Fetch live Put-Call Ratio from NSE option chain API.

    Returns the PCR (total PE OI / total CE OI) for NIFTY, or None if the
    fetch fails so that callers can decide on a safe fallback.
    """
    url = "https://www.nseindia.com/api/option-chain-indices?symbol=NIFTY"
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.nseindia.com/",
    }
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
            # NSE requires a cookie from the homepage first
            await client.get("https://www.nseindia.com", headers=headers)
            resp = await client.get(url, headers=headers)
            if resp.status_code != 200:
                print(f"[PCR] NSE API returned HTTP {resp.status_code} — skipping live PCR")
                return None
            data = resp.json()
            records = data.get("records", {}).get("data", [])
            total_ce_oi = sum(
                r.get("CE", {}).get("openInterest", 0) for r in records if isinstance(r, dict)
            )
            total_pe_oi = sum(
                r.get("PE", {}).get("openInterest", 0) for r in records if isinstance(r, dict)
            )
            if total_ce_oi == 0:
                print("[PCR] NSE data has zero CE OI — skipping live PCR")
                return None
            pcr = round(total_pe_oi / total_ce_oi, 4)
            print(f"[PCR] Live NSE PCR: {pcr:.4f} (PE OI {total_pe_oi:,} / CE OI {total_ce_oi:,})")
            return pcr
    except Exception as exc:
        print(f"[PCR] Failed to fetch live PCR from NSE: {exc}")
        return None


async def run(capital_inr: int = 2000, per_strategy_timeout: int = 120) -> dict:
    get_settings.cache_clear()
    get_market_data_provider.cache_clear()
    get_llm_client.cache_clear()

    settings = get_settings()
    provider = get_market_data_provider()
    llm = get_llm_client()

    if type(llm).__name__ != "ZAIClient":
        raise RuntimeError(f"Expected ZAIClient, got {type(llm).__name__}")

    expiries = next_thursday_list(4)
    primary_expiry = expiries[0]

    # Fetch global market data (US and European markets) in parallel with Indian market data
    global_market_task = asyncio.create_task(fetch_global_market_summary())

    # Try Groww first, fallback to yfinance
    market_context = await fetch_groww_context()
    data_source = "groww"
    
    if not market_context:
        print("[DataSource] Falling back to yfinance for market context")
        yf_context = await asyncio.wait_for(fetch_yf_context(), timeout=60)
        market_context = yf_context
        data_source = "yfinance"
    else:
        print(f"[DataSource] Using Groww market data")
        # Convert Groww context to yfinance-like structure for compatibility
        yf_context = {
            "NIFTY": {
                "latest_price": market_context["NIFTY"]["last_price"],
                "prior_close": market_context["NIFTY"]["close"],
            },
            "BANKNIFTY": {
                "latest_price": market_context["BANKNIFTY"]["last_price"],
                "prior_close": market_context["BANKNIFTY"]["close"],
            },
            "INDIAVIX": {
                "latest_close": market_context.get("INDIAVIX", {}).get("last_price", 0),
                "prior_close": market_context.get("INDIAVIX", {}).get("close", 0),
            },
        }

    # Skip provider.snapshot call that may fail with Groww - use yfinance data directly
    # groww_snap = await asyncio.wait_for(provider.snapshot(["NIFTY", "BANKNIFTY"], expiry=primary_expiry), timeout=60)
    groww_snap = []

    # Get global market data (should be ready by now)
    try:
        global_market_context = await asyncio.wait_for(global_market_task, timeout=30)
        print(f"[Global Markets] US direction: {global_market_context.get('us', {}).get('sentiment', {}).get('direction', 'unknown')}")
        print(f"[Global Markets] Europe direction: {global_market_context.get('europe', {}).get('sentiment', {}).get('direction', 'unknown')}")
        print(f"[Global Markets] Global direction: {global_market_context.get('global_direction', 'unknown')}")
    except Exception as e:
        print(f"[Global Markets] Failed to fetch: {e}")
        global_market_context = {"error": str(e)}

    snap_map = {row.get("symbol"): row for row in groww_snap}
    nifty_quote = snap_map.get("NIFTY", {}).get("quote", {})
    banknifty_quote = snap_map.get("BANKNIFTY", {}).get("quote", {})

    # Use Groww data if available, otherwise fall back to provider snapshot
    if data_source == "groww" and "NIFTY" in market_context:
        nifty_ctx = market_context["NIFTY"]
        nifty_last = nifty_ctx["last_price"]
        nifty_prior_close = nifty_ctx["close"]
        nifty_gap_pct = nifty_ctx["change_pct"]
        
        # Use Groww-derived metrics
        implied_vol = nifty_ctx.get("implied_volatility", 0)
        pcr = nifty_ctx.get("pcr", 1.0)
        
        # Calculate IV percentile based on VIX change
        vix_ctx = market_context.get("INDIAVIX", {})
        vix_latest = vix_ctx.get("last_price", 0)
        vix_prior = vix_ctx.get("close", 0)
        vix_jump = (vix_latest - vix_prior) / vix_prior if vix_prior else 0.0
        iv_percentile = min(0.98, max(0.35, 0.50 + max(vix_jump, 0.0) + implied_vol / 1000.0))
        
        # Calculate trend strength from gap
        trend_strength = min(0.95, abs(nifty_gap_pct) / 2.0 + 0.2)
        
        # Calculate realized vol
        realized_vol = min(0.6, 0.12 + abs(nifty_gap_pct) / 10.0)
        
        # Extract max pain and support/resistance from Groww
        max_pain = nifty_ctx.get("max_pain")
        support_resistance = nifty_ctx.get("support_resistance", {})
        
        print(f"[Groww Metrics] IV: {implied_vol:.2f}, PCR: {pcr:.2f}, Max Pain: {max_pain}, Trend: {trend_strength:.2f}")
    else:
        # Use yfinance fallback calculations
        nifty_prior_close = yf_context["NIFTY"]["prior_close"]
        nifty_last = float(nifty_quote.get("last_price") or yf_context["NIFTY"]["latest_price"])
        nifty_gap_pct = ((nifty_last - nifty_prior_close) / nifty_prior_close) * 100 if nifty_prior_close else 0.0

        vix_prior = yf_context["INDIAVIX"]["prior_close"]
        vix_latest = yf_context["INDIAVIX"]["latest_close"]
        vix_jump = (vix_latest - vix_prior) / vix_prior if vix_prior else 0.0

        implied_vol = float(nifty_quote.get("implied_volatility") or 0.0)
        iv_percentile = min(0.98, max(0.35, 0.50 + max(vix_jump, 0.0) + implied_vol / 1000.0))
        pcr = await _fetch_nse_pcr()  # Live PCR from NSE; None if unavailable
        if pcr is None:
            print("[PCR] ⚠️  Live PCR unavailable — using neutral fallback PCR=1.0 (equal PE/CE OI assumed)")
            pcr = 1.0
        trend_strength = min(0.95, abs(nifty_gap_pct) / 2.0 + 0.2)
        realized_vol = min(0.6, 0.12 + abs(nifty_gap_pct) / 10.0)
        
        max_pain = None
        support_resistance = {}

    class RuntimeMarketProvider:
        async def snapshot(self, symbols: list[str], expiry: str | None = None):
            rows = []
            for sym in symbols:
                quote = snap_map.get(sym, {}).get("quote", {})
                oc = snap_map.get(sym, {}).get("option_chain", {})
                rows.append(
                    {
                        "symbol": sym,
                        "timestamp": int(datetime.now(timezone.utc).timestamp()),
                        "quote": {
                            "ltp": float(quote.get("last_price") or yf_context[sym]["latest_price"]),
                            "change_pct": float(quote.get("day_change_perc") or nifty_gap_pct),
                        },
                        "option_chain": {
                            "expiry": expiry,
                            "pcr": pcr,
                            "iv_percentile": iv_percentile,
                            "raw_strikes_empty": isinstance(oc.get("strikes"), dict) and len(oc.get("strikes", {})) == 0,
                        },
                    }
                )
            return rows

    bus = InMemoryBus()
    memory = InMemoryMemoryStore()

    perception = PerceptionService(RuntimeMarketProvider(), memory, bus)
    drafting = DraftingService(llm, memory, bus)
    verification = VerificationService(memory, bus, settings)
    
    # FIX (BUG-07): Switch from InMemoryWorkflowRepository to SQLWorkflowRepository for persistence
    # Use SQLite as the database backend for workflow persistence across runs
    db_path = os.getenv('WORKFLOW_DB_PATH', 'data/workflows.db')
    os.makedirs(os.path.dirname(db_path), exist_ok=True) if os.path.dirname(db_path) else None
    database_url = os.getenv('WORKFLOW_DATABASE_URL', f'sqlite+aiosqlite:///{db_path}')
    
    workflow_repo = SQLWorkflowRepository(database_url)
    orchestrator = OrchestratorService(workflow_repo, bus, settings)
    
    translation = TranslationService(llm, memory, bus)
    await orchestrator.init()
    print(f"[Workflow Repository] Using persistent storage: {database_url}")

    perception_result = await asyncio.wait_for(
        perception.evaluate(
            PerceptionEvaluateRequest(
                symbols=["NIFTY"],
                timeframe="intraday",
                expiry=primary_expiry,
                features={
                    "realized_vol": realized_vol,
                    "iv_percentile": iv_percentile,
                    "pcr": pcr,
                    "trend_strength": trend_strength,
                    "implied_volatility": implied_vol or 0.0,
                    # BUG-06 VERIFIED: max_pain is converted to float with 0.0 fallback to avoid None type violation
                    "max_pain": float(max_pain) if max_pain else 0.0,
                    "nifty_gap_pct": nifty_gap_pct,
                },
            )
        ),
        timeout=40,
    )

    strategy_specs = [
        {"name": "ATM Momentum Long Call", "bias": "bullish", "risk_budget": 260, "intent": "BALANCE_BREAKOUT long only after close confirmation and wrong-fast stop."},
        {"name": "ATM Breakdown Long Put", "bias": "bearish", "risk_budget": 260, "intent": "REJECTION and continuation put scalp with hard invalidation."},
        {"name": "Bull Call Debit Spread", "bias": "bullish", "risk_budget": 300, "intent": "Defined-risk bullish debit spread for reversal continuation."},
        {"name": "Bear Put Debit Spread", "bias": "bearish", "risk_budget": 300, "intent": "Defined-risk bearish debit spread aligned to downtrend."},
        {"name": "Long Straddle ORB", "bias": "neutral", "risk_budget": 320, "intent": "Opening range breakout volatility expansion setup."},
        {"name": "Long Strangle Event Reaction", "bias": "neutral", "risk_budget": 280, "intent": "Lower-cost convexity setup for sharp move continuation."},
        {"name": "Micro Iron Fly", "bias": "neutral", "risk_budget": 240, "intent": "Premium-capture test only when movement compresses and liquidity is strong."},
    ]

    # Query unified_trade_manager for real portfolio state
    from scripts.unified_trade_manager import UnifiedTradeManager
    
    trade_manager = UnifiedTradeManager(
        db_path=os.getenv('TRADE_DB_PATH', 'data/trading.db'),
        state_path=os.getenv('TRADE_STATE_FILE', 'data/paper_trading_state.json')
    )
    
    # Get real portfolio state from open trades
    open_trades = trade_manager.get_open_trades()
    closed_trades = trade_manager.get_closed_trades(limit=100)
    stats = trade_manager.get_stats()
    
    # Calculate real portfolio metrics
    net_delta = 0.0
    margin_utilization = 0.0
    daily_pnl_pct = 0.0
    
    if open_trades:
        # Calculate net delta from open positions
        for trade in open_trades:
            # Estimate delta based on strategy type
            if 'call' in trade.strategy.lower() or trade.strategy.lower() in ['bull_call_spread', 'covered_call']:
                trade_delta = 0.35 * trade.quantity  # Approximate delta for long call
            elif 'put' in trade.strategy.lower() or trade.strategy.lower() in ['bear_put_spread']:
                trade_delta = -0.35 * trade.quantity  # Approximate delta for long put
            else:
                trade_delta = 0.0
            net_delta += trade_delta
        
        # Calculate margin utilization
        total_margin = sum(t.margin for t in open_trades if t.margin)
        capital = trade_manager.capital
        margin_utilization = total_margin / capital if capital > 0 else 0.0
    
    # Calculate daily P&L from recent closed trades
    today = date.today()
    todays_trades = [t for t in closed_trades 
                     if t.exit_time and t.exit_time.date() == today and t.pnl is not None]
    if todays_trades:
        daily_pnl = sum(t.pnl for t in todays_trades)
        daily_pnl_pct = daily_pnl / trade_manager.capital if trade_manager.capital > 0 else 0.0
    
    portfolio_state = PortfolioStatePayload(
        portfolio_id="paper-2000",
        net_delta=net_delta,  # FIX (BUG-05): Real net_delta from open positions
        net_vega_pct=0.01,
        margin_utilization=margin_utilization,  # FIX (BUG-05): Real margin utilization
        daily_pnl_pct=daily_pnl_pct,  # FIX (BUG-05): Real daily P&L
    )
    
    print(f"[Portfolio State] Open positions: {len(open_trades)}, Net delta: {net_delta:.2f}, "
          f"Margin utilization: {margin_utilization:.2%}, Daily P&L: {daily_pnl_pct:.2%}")

    runs: list[dict] = []
    for spec in strategy_specs:
        record = {
            "candidate": spec["name"],
            "requested_bias": spec["bias"],
            "risk_budget": spec["risk_budget"],
        }
        try:
            draft = await asyncio.wait_for(
                drafting.plan(
                    DraftingPlanRequest(
                        symbol="NIFTY",
                        bias=spec["bias"],
                        time_horizon="intraday",
                        risk_budget=spec["risk_budget"],
                        intent=spec["intent"],
                        regime_context=perception_result.regime_event.payload,
                        portfolio_state=portfolio_state,
                    )
                ),
                timeout=per_strategy_timeout,
            )
            audit = await asyncio.wait_for(
                verification.audit(
                    VerificationAuditRequest(
                        trade_plan=draft.trade_plan,
                        portfolio_state=portfolio_state,
                    )
                ),
                timeout=30,
            )
            wf = await asyncio.wait_for(orchestrator.start_workflow(WorkflowStartRequest(payload={"candidate": spec["name"]})), timeout=15)
            decision = await asyncio.wait_for(
                orchestrator.decide(
                    OrchestratorDecisionRequest(
                        workflow_id=wf.workflow_id,
                        trade_plan=draft.trade_plan,
                        audit=audit.audit,
                        portfolio_state=portfolio_state,
                    )
                ),
                timeout=30,
            )

            rr = round(draft.trade_plan.expected_return / draft.trade_plan.max_loss, 2) if draft.trade_plan.max_loss else None
            record.update(
                {
                    "status": "ok",
                    "draft_strategy": draft.trade_plan.strategy,
                    "plan_id": draft.trade_plan.plan_id,
                    "confidence": draft.trade_plan.confidence,
                    "max_loss": draft.trade_plan.max_loss,
                    "expected_return": draft.trade_plan.expected_return,
                    "risk_reward": rr,
                    "audit_decision": audit.audit.decision.value,
                    "audit_score": audit.audit.score,
                    "audit_findings": audit.audit.findings,
                    "orchestrator_status": decision.status.value,
                    "approval_required": decision.approval_required,
                    "reason": decision.reason,
                }
            )
        except Exception as exc:
            record.update({"status": "error", "error_type": type(exc).__name__, "error": str(exc)})

        runs.append(record)

    ok_runs = [r for r in runs if r.get("status") == "ok"]
    ranked = sorted(
        ok_runs,
        key=lambda x: (
            1 if x.get("audit_decision") == "pass" else 0,
            x.get("risk_reward") or 0,
            x.get("confidence") or 0,
        ),
        reverse=True,
    )

    tradability_result: dict | None = None
    tradability_source: dict | None = None
    populated = await first_populated_chain(provider, ["NIFTY", "BANKNIFTY", "FINNIFTY", "SENSEX"], expiries)
    if populated:
        selected_underlying, selected_expiry, _ = populated
        tradability_result = await run_contract_tradability_pass(
            provider,
            underlying=selected_underlying,
            expiry=selected_expiry,
            spread_threshold_pct=0.30,
            strike_window=5,
        )
        tradability_source = {"underlying": selected_underlying, "expiry": selected_expiry}
    else:
        tradability_result = {
            "status": "INSUFFICIENT_DATA",
            "missing_fields": ["option_chain.strikes (all monitored underlyings/expiries empty)"],
            "shortlist": [],
            "rejects": [],
        }

    try:
        translated = await asyncio.wait_for(
            translation.narrate(
                TranslationNarrateRequest(
                    audience="trader",
                    context={
                        "capital_inr": capital_inr,
                        "top_candidates": ranked[:3],
                        "regime": perception_result.regime_event.payload,
                        "market": {
                            "nifty_last": nifty_last,
                            "nifty_gap_pct": nifty_gap_pct,
                            "indiavix_latest": vix_latest,
                        },
                        "global_markets": {
                            "us_direction": global_market_context.get("us", {}).get("sentiment", {}).get("direction"),
                            "us_vix": global_market_context.get("us", {}).get("sentiment", {}).get("vix_level"),
                            "us_spx_change": global_market_context.get("us", {}).get("sentiment", {}).get("spx_change_pct"),
                            "us_nasdaq_change": global_market_context.get("us", {}).get("sentiment", {}).get("nasdaq_change_pct"),
                            "europe_direction": global_market_context.get("europe", {}).get("sentiment", {}).get("direction"),
                            "europe_avg_change": global_market_context.get("europe", {}).get("sentiment", {}).get("average_change_pct"),
                            "global_direction": global_market_context.get("global_direction"),
                            "overnight_gap_risk": global_market_context.get("overnight_gap_risk"),
                        },
                        "tradability": tradability_result,
                    },
                )
            ),
            timeout=70,
        )
        translation_payload = {
            "summary": translated.narrative.summary,
            "details": translated.narrative.details,
            "actions": translated.narrative.actions,
        }
    except Exception as exc:
        translation_payload = {"error": str(exc), "error_type": type(exc).__name__}

    return {
        "run_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "paper_observation_real_zai",
        "llm_client": type(llm).__name__,
        "groww_provider": type(provider).__name__,
        "data_source": data_source,
        "market_summary": {
            "nifty_last": nifty_last,
            "nifty_gap_pct_vs_prior_close": nifty_gap_pct,
            "banknifty_last": float(banknifty_quote.get("last_price") or market_context.get("BANKNIFTY", {}).get("last_price", 0)),
            "indiavix_latest_close": market_context.get("INDIAVIX", {}).get("last_price", vix_latest if 'vix_latest' in dir() else 0),
        },
        "market_context": {
            "india": {
                "nifty": market_context.get("NIFTY", {}),
                "banknifty": market_context.get("BANKNIFTY", {}),
                "indiavix": market_context.get("INDIAVIX", {}),
            },
            "us": {
                "spx_change": global_market_context.get("us", {}).get("sentiment", {}).get("spx_change_pct"),
                "vix": global_market_context.get("us", {}).get("sentiment", {}).get("vix_level"),
                "nasdaq_change": global_market_context.get("us", {}).get("sentiment", {}).get("nasdaq_change_pct"),
                "key_stocks": {
                    "aapl": global_market_context.get("us", {}).get("key_stocks", {}).get("apple", {}).get("change_pct"),
                    "msft": global_market_context.get("us", {}).get("key_stocks", {}).get("microsoft", {}).get("change_pct"),
                    "tsla": global_market_context.get("us", {}).get("key_stocks", {}).get("tesla", {}).get("change_pct"),
                    "nvda": global_market_context.get("us", {}).get("key_stocks", {}).get("nvidia", {}).get("change_pct"),
                },
                "direction": global_market_context.get("us", {}).get("sentiment", {}).get("direction"),
                "vix_sentiment": global_market_context.get("us", {}).get("sentiment", {}).get("vix_sentiment"),
            },
            "europe": {
                "dax_change": global_market_context.get("europe", {}).get("indices", {}).get("dax", {}).get("change_pct"),
                "ftse_change": global_market_context.get("europe", {}).get("indices", {}).get("ftse", {}).get("change_pct"),
                "cac_change": global_market_context.get("europe", {}).get("indices", {}).get("cac", {}).get("change_pct"),
                "stoxx50_change": global_market_context.get("europe", {}).get("indices", {}).get("stoxx50", {}).get("change_pct"),
                "eur_usd": global_market_context.get("europe", {}).get("currencies", {}).get("eur_usd", {}).get("rate"),
                "gbp_usd": global_market_context.get("europe", {}).get("currencies", {}).get("gbp_usd", {}).get("rate"),
                "direction": global_market_context.get("europe", {}).get("sentiment", {}).get("direction"),
            },
            "global_direction": global_market_context.get("global_direction"),
            "overnight_gap_risk": global_market_context.get("overnight_gap_risk"),
        },
        "global_market_context_raw": global_market_context,
        "perception_regime": perception_result.regime_event.payload,
        "strategy_trials": runs,
        "ranked_top3": ranked[:3],
        "tradability_source": tradability_source,
        "tradability_pass": tradability_result,
        "translation": translation_payload,
        "risk_policy": {
            "capital_inr": capital_inr,
            "max_loss_per_trade_inr": 320,
            "daily_max_loss_inr": 600,
            "trade_count_cap": 5,
            "execution": "human_approval_required",
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run pre-market multi-agent workflow with real Z.AI")
    parser.add_argument("--capital", type=int, default=2000)
    parser.add_argument("--per-strategy-timeout", type=int, default=120)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    result = asyncio.run(run(capital_inr=args.capital, per_strategy_timeout=args.per_strategy_timeout))
    print(json.dumps(result, indent=2, default=str))
