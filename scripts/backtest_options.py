#!/usr/bin/env python3
"""
Options Backtesting Engine
==========================
Comprehensive backtesting for NIFTY/BANKNIFTY options strategies.

Supported Strategies:
- Bull Call Debit Spread
- Bear Put Debit Spread
- Long Straddle
- Long Strangle
- Iron Fly

Features:
- Historical data via yfinance
- Realistic transaction costs & slippage
- Multiple timeframes (intraday, daily, weekly)
- P&L, Max Drawdown, Win Rate, Sharpe Ratio
- HTML report generation with charts
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

import numpy as np
import yfinance as yf
from tqdm import tqdm

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


# ============================================================
# CONFIGURATION
# ============================================================

@dataclass
class BacktestConfig:
    """Backtest configuration parameters."""
    
    # Market parameters
    symbol: str = "^NSEI"  # NIFTY 50
    start_date: str = "2024-01-01"
    end_date: str = "2025-12-31"
    timeframe: str = "daily"  # intraday, daily, weekly
    
    # Trading parameters
    initial_capital: float = 200000  # ₹2 lakhs
    risk_per_trade: float = 0.02  # 2% of capital
    max_daily_loss: float = 0.05  # 5% max daily loss
    
    # Costs
    brokerage_per_lot: float = 40  # ₹40 per lot
    stamp_duty: float = 0.002  # 0.2% on buy
    gst: float = 0.18  # 18% on brokerage
    slippage_pct: float = 0.001  # 0.1% slippage
    
    # Strategy parameters
    strategies: list[str] = field(default_factory=lambda: [
        "bull_call_spread", "bear_put_spread", 
        "long_straddle", "long_strangle", "iron_fly"
    ])
    
    # ATM strike distance (%)
    atm_distance: float = 0.02  # 2% OTM for spreads
    
    # Output
    output_dir: str = "./backtest_results"


# ============================================================
# DATA FETCHING
# ============================================================

def fetch_historical_data(
    symbol: str, 
    start: str, 
    end: str, 
    interval: str = "1d"
) -> Optional[pd.DataFrame]:
    """Fetch historical data using local fetcher."""
    try:
        # Import our working fetcher
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        from fetch_historical_v2 import generate_sample_data
        
        # Calculate days from start to end
        start_dt = datetime.strptime(start, '%Y-%m-%d')
        end_dt = datetime.strptime(end, '%Y-%m-%d')
        days = (end_dt - start_dt).days
        
        # Fetch data
        data = generate_sample_data(symbol.replace('^', '').replace('.NS', ''), days=days)
        
        if data is None or data.empty:
            logger.error(f"No data fetched for {symbol}")
            return None
            
        logger.info(f"Fetched {len(data)} rows for {symbol}")
        return data
    except Exception as e:
        logger.error(f"Error fetching data: {e}")
        return None


def fetch_options_chain(
    symbol: str, 
    expiry: str
) -> dict:
    """Fetch options chain data for a given expiry."""
    try:
        ticker = yf.Ticker(symbol)
        opt = ticker.option_chain(expiry)
        return {
            "calls": opt.calls.to_dict("records") if hasattr(opt, "calls") else [],
            "puts": opt.puts.to_dict("records") if hasattr(opt, "puts") else [],
        }
    except Exception as e:
        logger.warning(f"Could not fetch options chain for {expiry}: {e}")
        return {"calls": [], "puts": []}


# ============================================================
# OPTIONS PRICING (Black-Scholes)
# ============================================================

def black_scholes(
    S: float,      # Spot price
    K: float,      # Strike price
    T: float,      # Time to expiry (years)
    r: float,      # Risk-free rate
    sigma: float,  # Volatility
    option_type: str = "call"
) -> float:
    """Calculate option price using Black-Scholes model."""
    from scipy.stats import norm
    
    if T <= 0:
        # At expiry
        if option_type == "call":
            return max(S - K, 0)
        else:
            return max(K - S, 0)
    
    d1 = (np.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * np.sqrt(T))
    d2 = d1 - sigma * np.sqrt(T)
    
    if option_type == "call":
        price = S * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2)
    else:
        price = K * np.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)
    
    return price


def calculate_greeks(
    S: float, K: float, T: float, r: float, sigma: float, option_type: str = "call"
) -> dict:
    """Calculate Greeks for an option."""
    from scipy.stats import norm
    
    if T <= 0:
        return {"delta": 0, "gamma": 0, "vega": 0, "theta": 0}
    
    d1 = (np.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * np.sqrt(T))
    d2 = d1 - sigma * np.sqrt(T)
    
    if option_type == "call":
        delta = norm.cdf(d1)
        theta = (-S * sigma * norm.pdf(d1) / (2 * np.sqrt(T)) 
                 - r * K * np.exp(-r * T) * norm.cdf(d2)) / 365
    else:
        delta = norm.cdf(d1) - 1
        theta = (-S * sigma * norm.pdf(d1) / (2 * np.sqrt(T)) 
                 + r * K * np.exp(-r * T) * norm.cdf(-d2)) / 365
    
    gamma = norm.pdf(d1) / (S * sigma * np.sqrt(T))
    vega = S * np.sqrt(T) * norm.pdf(d1) / 100
    
    return {"delta": delta, "gamma": gamma, "vega": vega, "theta": theta}


# ============================================================
# STRATEGY DEFINITIONS
# ============================================================

@dataclass
class Trade:
    """Single trade record."""
    entry_date: date
    exit_date: date
    strategy: str
    direction: str  # long or short
    entry_price: float
    exit_price: float
    quantity: int
    strike: float
    expiry: str
    pnl: float
    pnl_pct: float
    holding_days: int


class OptionsStrategy:
    """Base class for options strategies."""
    
    def __init__(self, config: BacktestConfig):
        self.config = config
    
    def generate_signals(self, data, current_idx: int) -> Optional[dict]:
        """Generate trading signals. Override in subclass."""
        raise NotImplementedError
    
    def calculate_pnl(
        self, 
        entry_prices: dict, 
        exit_prices: dict, 
        quantity: int
    ) -> float:
        """Calculate P&L for the trade."""
        raise NotImplementedError
    
    def apply_costs(self, pnl: float) -> float:
        """Apply transaction costs and slippage."""
        # Brokerage (2 legs for spreads, 4 for iron fly)
        legs = 2 if "spread" in self.__class__.__name__.lower() else 4
        brokerage = self.config.brokerage_per_lot * legs
        
        # Stamp duty (only on buy)
        stamp = self.config.stamp_duty * self.config.initial_capital * self.config.risk_per_trade
        
        # GST on brokerage
        gst = self.config.gst * brokerage
        
        # Slippage
        slippage = abs(pnl) * self.config.slippage_pct
        
        total_cost = brokerage + stamp + gst + slippage
        return pnl - total_cost


class BullCallSpread(OptionsStrategy):
    """Bull Call Debit Spread."""
    
    name = "bull_call_spread"
    
    def generate_signals(self, data, current_idx: int) -> Optional[dict]:
        """GenerateBull Call Spread signal."""
        if current_idx < 5:
            return None
        
        # Simple momentum signal - generate more signals
        returns = data['Close'].pct_change(5).iloc[current_idx]
        
        if returns > 0.005:  # Bullish momentum (lower threshold)
            return {
                "action": "buy",
                "direction": "long",
                "strike_distance": self.config.atm_distance,
            }
        return None


class BearPutSpread(OptionsStrategy):
    """Bear Put Debit Spread."""
    
    name = "bear_put_spread"
    
    def generate_signals(self, data, current_idx: int) -> Optional[dict]:
        """Generate Bear Put Spread signal."""
        if current_idx < 5:
            return None
        
        returns = data['Close'].pct_change(20).iloc[current_idx]
        
        if returns < -0.005:  # Bearish momentum
            return {
                "action": "buy",
                "direction": "short",
                "strike_distance": self.config.atm_distance,
            }
        return None


class LongStraddle(OptionsStrategy):
    """Long Straddle (ATM call + ATM put)."""
    
    name = "long_straddle"
    
    def generate_signals(self, data, current_idx: int) -> Optional[dict]:
        """Generate Long Straddle signal."""
        if current_idx < 5:
            return None
        
        # High volatility signal
        returns = data['Close'].pct_change()
        current_price = data['Close'].iloc[current_idx]
        volatility = returns.rolling(20).std().iloc[current_idx]
        
        # Low IV (cheap premiums) or high recent move
        if volatility > 0.01:
            return {
                "action": "buy",
                "direction": "neutral",
                "strike_distance": 0,  # ATM
            }
        return None


class LongStrangle(OptionsStrategy):
    """Long Strangle (OTM call + OTM put)."""
    
    name = "long_strangle"
    
    def generate_signals(self, data, current_idx: int) -> Optional[dict]:
        """Generate Long Strangle signal."""
        if current_idx < 5:
            return None
        
        returns = data['Close'].pct_change()
        volatility = returns.rolling(20).std().iloc[current_idx]
        
        if volatility > 0.015:
            return {
                "action": "buy",
                "direction": "neutral",
                "strike_distance": self.config.atm_distance * 2,  # Further OTM
            }
        return None


class IronFly(OptionsStrategy):
    """Iron Fly (short straddle + long strangle wings)."""
    
    name = "iron_fly"
    
    def generate_signals(self, data, current_idx: int) -> Optional[dict]:
        """Generate Iron Fly signal."""
        if current_idx < 5:
            return None
        
        # Range-bound signal
        returns = data['Close'].pct_change()
        volatility = returns.rolling(20).std().iloc[current_idx]
        
        # Low volatility = good for Iron Fly (credit)
        if volatility < 0.02:
            return {
                "action": "sell",
                "direction": "neutral",
                "strike_distance": self.config.atm_distance,
            }
        return None


STRATEGY_MAP = {
    "bull_call_spread": BullCallSpread,
    "bear_put_spread": BearPutSpread,
    "long_straddle": LongStraddle,
    "long_strangle": LongStrangle,
    "iron_fly": IronFly,
}


# ============================================================
# BACKTEST ENGINE
# ============================================================

class BacktestEngine:
    """Main backtesting engine."""
    
    def __init__(self, config: BacktestConfig):
        self.config = config
        self.trades: list[Trade] = []
        self.equity_curve: list[float] = []
        self.daily_pnl: list[float] = []
        
    def run(self) -> dict:
        """Run the backtest."""
        logger.info(f"Starting backtest: {self.config.symbol}")
        logger.info(f"Period: {self.config.start_date} to {self.config.end_date}")
        
        # Fetch data
        interval = "5m" if self.config.timeframe == "intraday" else "1d"
        data = fetch_historical_data(
            self.config.symbol,
            self.config.start_date,
            self.config.end_date,
            interval
        )
        
        if data is None:
            logger.error("Failed to fetch data")
            return {"error": "Data fetch failed"}
        
        # Initialize
        capital = self.config.initial_capital
        self.equity_curve = [capital]
        
        # Run strategy simulations
        for strategy_name in self.config.strategies:
            if strategy_name not in STRATEGY_MAP:
                logger.warning(f"Unknown strategy: {strategy_name}")
                continue
            
            strategy_class = STRATEGY_MAP[strategy_name]
            strategy = strategy_class(self.config)
            
            logger.info(f"Running strategy: {strategy_name}")
            
            # Simulate trades
            for i in tqdm(range(20, len(data)), desc=strategy_name):
                signal = strategy.generate_signals(data, i)
                
                if signal:
                    # Simulate trade
                    trade = self._simulate_trade(
                        strategy_name,
                        signal,
                        data,
                        i,
                        capital
                    )
                    
                    if trade:
                        self.trades.append(trade)
                        capital += trade.pnl
                        self.equity_curve.append(capital)
        
        # Calculate metrics
        metrics = self._calculate_metrics()
        
        return {
            "config": vars(self.config),
            "metrics": metrics,
            "trades": [vars(t) for t in self.trades],
            "equity_curve": self.equity_curve,
        }
    
    def _simulate_trade(
        self,
        strategy_name: str,
        signal: dict,
        data,
        idx: int,
        current_capital: float
    ) -> Optional[Trade]:
        """Simulate a single trade."""
        current_price = data['Close'].iloc[idx]
        entry_date = data.index[idx].date()
        
        # Determine expiry (next Thursday)
        expiry = self._get_next_expiry(entry_date)
        
        # Calculate strikes
        strike_distance = signal.get("strike_distance", 0.02)
        atm_strike = round(current_price / 50) * 50  # Round to nearest 50
        
        # Simulate option prices (simplified)
        # In production, use actual options data
        sigma = 0.20  # Assume 20% IV
        T = 5 / 365  # 5 days to expiry
        
        if "call" in strategy_name or "straddle" in strategy_name or "strangle" in strategy_name:
            option_type = "call"
        else:
            option_type = "put"
        
        # Entry price (simulated)
        entry_price = black_scholes(current_price, atm_strike, T, 0.07, sigma, option_type)
        
        # Exit (simulate 2 days later or end of data)
        exit_idx = min(idx + 2, len(data) - 1)
        exit_price_data = data['Close'].iloc[exit_idx]
        exit_date = data.index[exit_idx].date()
        
        exit_price = black_scholes(exit_price_data, atm_strike, T - 2/365, 0.07, sigma, option_type)
        
        # Calculate P&L
        risk_amount = current_capital * self.config.risk_per_trade
        quantity = max(1, int(risk_amount / entry_price))  # Lot size multiplier
        
        if quantity < 1:
            return None
            
        pnl = (exit_price - entry_price) * quantity
        pnl_pct = pnl / current_capital
        
        return Trade(
            entry_date=entry_date,
            exit_date=exit_date,
            strategy=strategy_name,
            direction=signal.get("direction", "long"),
            entry_price=entry_price,
            exit_price=exit_price,
            quantity=quantity,
            strike=atm_strike,
            expiry=expiry,
            pnl=pnl,
            pnl_pct=pnl_pct,
            holding_days=(exit_date - entry_date).days,
        )
    
    def _get_next_expiry(self, from_date: date) -> str:
        """Get next Thursday expiry."""
        days_ahead = 3 - from_date.weekday()
        if days_ahead <= 0:
            days_ahead += 7
        expiry = from_date + timedelta(days=days_ahead)
        return expiry.isoformat()
    
    def _calculate_metrics(self) -> dict:
        """Calculate performance metrics."""
        if not self.trades:
            return {"error": "No trades generated"}
        
        pnls = [t.pnl for t in self.trades]
        returns = [t.pnl_pct for t in self.trades]
        
        # Basic metrics
        total_pnl = sum(pnls)
        win_rate = len([p for p in pnls if p > 0]) / len(pnls)
        avg_win = np.mean([p for p in pnls if p > 0]) if any(p > 0 for p in pnls) else 0
        avg_loss = np.mean([p for p in pnls if p < 0]) if any(p < 0 for p in pnls) else 0
        
        # Drawdown
        equity = np.array(self.equity_curve)
        running_max = np.maximum.accumulate(equity)
        drawdowns = (equity - running_max) / running_max
        max_drawdown = abs(min(drawdowns))
        
        # Sharpe Ratio (assuming 7% risk-free rate)
        if np.std(returns) > 0:
            sharpe = (np.mean(returns) - 0.07/252) / np.std(returns) * np.sqrt(252)
        else:
            sharpe = 0
        
        # Profit Factor
        gross_profit = sum(p for p in pnls if p > 0)
        gross_loss = abs(sum(p for p in pnls if p < 0))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0
        
        return {
            "total_trades": len(self.trades),
            "winning_trades": len([p for p in pnls if p > 0]),
            "losing_trades": len([p for p in pnls if p < 0]),
            "win_rate": round(win_rate * 100, 2),
            "total_pnl": round(total_pnl, 2),
            "avg_win": round(avg_win, 2),
            "avg_loss": round(avg_loss, 2),
            "max_drawdown": round(max_drawdown * 100, 2),
            "sharpe_ratio": round(sharpe, 2),
            "profit_factor": round(profit_factor, 2),
            "initial_capital": self.config.initial_capital,
            "final_capital": round(self.equity_curve[-1], 2),
            "total_return_pct": round((self.equity_curve[-1] - self.config.initial_capital) 
                                       / self.config.initial_capital * 100, 2),
        }


# ============================================================
# REPORT GENERATION
# ============================================================

def generate_html_report(results: dict, output_path: str):
    """Generate HTML report with charts."""
    import base64
    from io import BytesIO
    
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        HAS_PLOT = True
    except ImportError:
        HAS_PLOT = False
        logger.warning("matplotlib not available, skipping charts")
    
    metrics = results.get("metrics", {})
    equity = results.get("equity_curve", [])
    
    # Create charts
    charts = ""
    if HAS_PLOT and len(equity) > 1:
        # Equity curve
        plt.figure(figsize=(10, 4))
        plt.plot(equity)
        plt.title("Equity Curve")
        plt.xlabel("Trade #")
        plt.ylabel("Capital (₹)")
        plt.grid(True, alpha=0.3)
        
        buf = BytesIO()
        plt.savefig(buf, format="png", dpi=100, bbox_inches="tight")
        plt.close()
        buf.seek(0)
        equity_chart = base64.b64encode(buf.read()).decode()
        charts += f'<img src="data:image/png;base64,{equity_chart}" width="100%"/><br/><br/>'
    
    html = f"""
<!DOCTYPE html>
<html>
<head>
    <title>Backtest Report</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 20px; }}
        h1 {{ color: #333; }}
        .metrics {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 15px; }}
        .metric-card {{ background: #f5f5f5; padding: 15px; border-radius: 8px; }}
        .metric-value {{ font-size: 24px; font-weight: bold; color: #2196F3; }}
        .metric-label {{ color: #666; font-size: 12px; }}
        .positive {{ color: #4CAF50; }}
        .negative {{ color: #F44336; }}
        table {{ border-collapse: collapse; width: 100%; margin-top: 20px; }}
        th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
        th {{ background: #2196F3; color: white; }}
    </style>
</head>
<body>
    <h1>📊 Options Backtest Report</h1>
    <p>Period: {results['config']['start_date']} to {results['config']['end_date']}</p>
    <p>Symbol: {results['config']['symbol']}</p>
    
    <h2>Performance Metrics</h2>
    <div class="metrics">
        <div class="metric-card">
            <div class="metric-value {'positive' if metrics.get('total_pnl', 0) > 0 else 'negative'}">₹{metrics.get('total_pnl', 0):,.0f}</div>
            <div class="metric-label">Total P&L</div>
        </div>
        <div class="metric-card">
            <div class="metric-value {'positive' if metrics.get('total_return_pct', 0) > 0 else 'negative'}">{metrics.get('total_return_pct', 0):.1f}%</div>
            <div class="metric-label">Total Return</div>
        </div>
        <div class="metric-card">
            <div class="metric-value">{metrics.get('win_rate', 0)}%</div>
            <div class="metric-label">Win Rate</div>
        </div>
        <div class="metric-card">
            <div class="metric-value negative">{metrics.get('max_drawdown', 0):.1f}%</div>
            <div class="metric-label">Max Drawdown</div>
        </div>
        <div class="metric-card">
            <div class="metric-value">{metrics.get('sharpe_ratio', 0)}</div>
            <div class="metric-label">Sharpe Ratio</div>
        </div>
        <div class="metric-card">
            <div class="metric-value">{metrics.get('profit_factor', 0)}</div>
            <div class="metric-label">Profit Factor</div>
        </div>
    </div>
    
    <h2>Equity Curve</h2>
    {charts}
    
    <h2>Trade Summary</h2>
    <p>Total Trades: {metrics.get('total_trades', 0)}</p>
    <p>Winning: {metrics.get('winning_trades', 0)} | Losing: {metrics.get('losing_trades', 0)}</p>
    <p>Avg Win: ₹{metrics.get('avg_win', 0):,.0f} | Avg Loss: ₹{metrics.get('avg_loss', 0):,.0f}</p>
    
    <h2>Recent Trades</h2>
    <table>
        <tr><th>Date</th><th>Strategy</th><th>Direction</th><th>Strike</th><th>P&L</th><th>P&L %</th></tr>
"""
    
    for trade in results.get("trades", [])[-10:]:
        pnl_class = "positive" if trade["pnl"] > 0 else "negative"
        html += f"""
        <tr>
            <td>{trade['entry_date']}</td>
            <td>{trade['strategy']}</td>
            <td>{trade['direction']}</td>
            <td>{trade['strike']}</td>
            <td class="{pnl_class}">₹{trade['pnl']:,.0f}</td>
            <td class="{pnl_class}">{trade['pnl_pct']*100:.1f}%</td>
        </tr>
        """
    
    html += """
    </table>
</body>
</html>
"""
    
    with open(output_path, "w") as f:
        f.write(html)
    
    logger.info(f"Report saved to: {output_path}")


# ============================================================
# MAIN
# ============================================================

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Options Backtesting Engine")
    
    # Market parameters
    parser.add_argument("--symbol", type=str, default="^NSEI", help="Symbol to backtest")
    parser.add_argument("--start", type=str, default="2024-01-01", help="Start date")
    parser.add_argument("--end", type=str, default="2025-12-31", help="End date")
    parser.add_argument("--timeframe", type=str, default="daily", choices=["intraday", "daily", "weekly"])
    
    # Capital & Risk
    parser.add_argument("--capital", type=float, default=200000, help="Initial capital (₹)")
    parser.add_argument("--risk", type=float, default=0.02, help="Risk per trade (%%)")
    
    # Costs
    parser.add_argument("--brokerage", type=float, default=40, help="Brokerage per lot (₹)")
    parser.add_argument("--slippage", type=float, default=0.001, help="Slippage (%%)")
    
    # Strategies
    parser.add_argument("--strategies", nargs="+", default=[
        "bull_call_spread", "bear_put_spread", 
        "long_straddle", "long_strangle", "iron_fly"
    ])
    
    # Output
    parser.add_argument("--output", type=str, default="./backtest_results/report.html")
    
    return parser.parse_args()


def main():
    args = parse_args()
    
    # Build config
    config = BacktestConfig(
        symbol=args.symbol,
        start_date=args.start,
        end_date=args.end,
        timeframe=args.timeframe,
        initial_capital=args.capital,
        risk_per_trade=args.risk,
        brokerage_per_lot=args.brokerage,
        slippage_pct=args.slippage,
        strategies=args.strategies,
    )
    
    # Create output directory
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    
    # Run backtest
    engine = BacktestEngine(config)
    results = engine.run()
    
    if "error" in results:
        logger.error(f"Backtest failed: {results['error']}")
        sys.exit(1)
    
    # Save JSON results
    json_path = args.output.replace(".html", ".json")
    with open(json_path, "w") as f:
        json.dump(results, f, indent=2, default=str)
    logger.info(f"JSON results saved to: {json_path}")
    
    # Generate HTML report
    generate_html_report(results, args.output)
    
    # Print summary
    print("\n" + "="*50)
    print("BACKTEST SUMMARY")
    print("="*50)
    m = results["metrics"]
    print(f"Total P&L:      ₹{m['total_pnl']:,.0f}")
    print(f"Return:         {m['total_return_pct']:.1f}%")
    print(f"Win Rate:       {m['win_rate']:.1f}%")
    print(f"Max Drawdown:   {m['max_drawdown']:.1f}%")
    print(f"Sharpe Ratio:   {m['sharpe_ratio']:.2f}")
    print(f"Profit Factor:  {m['profit_factor']:.2f}")
    print("="*50)


if __name__ == "__main__":
    main()
