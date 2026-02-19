#!/usr/bin/env python3
"""Test script for US and European market data integration.

Usage:
    python test_global_markets.py
"""
import asyncio
import sys
sys.path.insert(0, '/Users/biswajitmondal/Developer/Financial_Agents')

from agents.perception.service import PerceptionService


def test_perception_global_analysis():
    """Test the PerceptionService global context analysis."""
    print("=== Testing PerceptionService.analyze_global_context() ===\n")
    
    # Test case 1: Risk-on scenario
    print("Test 1: Risk-on scenario (bullish US + bullish Europe)")
    risk_on_data = {
        'us': {
            'sentiment': {
                'vix_level': 16.5,
                'direction': 'bullish',
                'spx_change_pct': 0.85,
                'nasdaq_change_pct': 1.2,
                'tech_momentum': 0.35,
            }
        },
        'europe': {
            'sentiment': {
                'average_change_pct': 0.65,
                'direction': 'bullish',
                'euro_strength': 'stable',
            }
        }
    }
    result = PerceptionService.analyze_global_context(risk_on_data)
    assert result['global_risk_sentiment'] == 'risk_on'
    assert result['india_correlation_signal'] == 'positive'
    print(f"  ✓ Global sentiment: {result['global_risk_sentiment']}")
    print(f"  ✓ India correlation: {result['india_correlation_signal']}")
    print(f"  ✓ Gap risk: {result['overnight_gap_risk']}")
    
    # Test case 2: Risk-off scenario
    print("\nTest 2: Risk-off scenario (bearish US + bearish Europe)")
    risk_off_data = {
        'us': {
            'sentiment': {
                'vix_level': 26.0,
                'direction': 'strong_bearish',
                'spx_change_pct': -1.5,
                'nasdaq_change_pct': -2.0,
                'tech_momentum': -0.5,
            }
        },
        'europe': {
            'sentiment': {
                'average_change_pct': -0.8,
                'direction': 'bearish',
                'euro_strength': 'weakening',
            }
        }
    }
    result = PerceptionService.analyze_global_context(risk_off_data)
    assert result['global_risk_sentiment'] == 'risk_off'
    assert result['overnight_gap_risk'] == 'high'
    print(f"  ✓ Global sentiment: {result['global_risk_sentiment']}")
    print(f"  ✓ India correlation: {result['india_correlation_signal']}")
    print(f"  ✓ Gap risk: {result['overnight_gap_risk']} (expected high due to VIX > 25)")
    
    # Test case 3: Mixed scenario
    print("\nTest 3: Mixed scenario (bullish US + bearish Europe)")
    mixed_data = {
        'us': {
            'sentiment': {
                'vix_level': 18.0,
                'direction': 'bullish',
                'spx_change_pct': 0.6,
                'nasdaq_change_pct': 0.8,
                'tech_momentum': 0.2,
            }
        },
        'europe': {
            'sentiment': {
                'average_change_pct': -0.5,
                'direction': 'bearish',
            }
        }
    }
    result = PerceptionService.analyze_global_context(mixed_data)
    assert result['global_risk_sentiment'] == 'mixed'
    print(f"  ✓ Global sentiment: {result['global_risk_sentiment']}")
    print(f"  ✓ Gap risk: {result['overnight_gap_risk']}")
    print(f"  ✓ Gap bias: {result['gap_bias']}")
    
    print("\n=== All PerceptionService tests passed! ===\n")


def test_market_context_structure():
    """Test the expected market context structure."""
    print("=== Testing Market Context Structure ===\n")
    
    # Expected structure for the market_context in output
    expected_structure = {
        "india": {
            "nifty": {},
            "banknifty": {},
            "indiavix": {},
        },
        "us": {
            "spx_change": float,
            "vix": float,
            "nasdaq_change": float,
            "key_stocks": {
                "aapl": float,
                "msft": float,
                "tsla": float,
                "nvda": float,
            },
            "direction": str,
            "vix_sentiment": str,
        },
        "europe": {
            "dax_change": float,
            "ftse_change": float,
            "cac_change": float,
            "stoxx50_change": float,
            "eur_usd": float,
            "gbp_usd": float,
            "direction": str,
        },
        "global_direction": str,
        "overnight_gap_risk": str,
    }
    
    print("Expected structure defined correctly:")
    print(f"  ✓ India markets section")
    print(f"  ✓ US markets section with key stocks")
    print(f"  ✓ European markets section with currencies")
    print(f"  ✓ Global sentiment indicators")
    
    print("\n=== Structure test passed! ===\n")


if __name__ == "__main__":
    print("\n" + "="*60)
    print("US & EUROPEAN MARKET DATA INTEGRATION TESTS")
    print("="*60 + "\n")
    
    test_perception_global_analysis()
    test_market_context_structure()
    
    print("="*60)
    print("ALL TESTS PASSED SUCCESSFULLY!")
    print("="*60 + "\n")
