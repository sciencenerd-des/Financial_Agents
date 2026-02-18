# Perception Agent: Multi-Dimensional Market Regime Detector

## Table of Contents
1. [Architecture Overview](#architecture-overview)
2. [Data Ingestion Pipeline](#data-ingestion-pipeline)
3. [Regime Classification Engine](#regime-classification-engine)
4. [IV Surface Engine](#iv-surface-engine)
5. [Institutional Flow Detection](#institutional-flow-detection)
6. [Alert Generation Protocol](#alert-generation-protocol)
7. [Technology Stack](#technology-stack)
8. [Implementation Guide](#implementation-guide)

---

## Architecture Overview

The perception agent operates as a **continuous market state machine**. It does not watch for
discrete thresholds — it maintains a real-time probabilistic model of the market's current
regime and its transition probabilities. The trader never asks "what is the market doing?" —
the agent continuously tells them what kind of market they are in and whether it is about to
change.

## Data Ingestion Pipeline

### Primary Data Streams

**Level 2 Order Book Data**
- Full depth order book snapshots for NIFTY, BANKNIFTY, FINNIFTY futures
- Sampling: 500ms intervals
- Provides: bid-ask spread dynamics, order book imbalance ratios, large-order detection
- Sources: NSE co-location feed, broker WebSocket APIs (Zerodha Kite Connect, Angel SmartAPI)

**Option Chain Snapshots**
- Complete option chain (all active strikes, all expiries) every 3 seconds during market hours
- Fields: LTP, bid/ask, volume, open interest, change in OI
- Feeds the IV surface construction engine
- Sources: Groww API, NSE bhav copy, broker APIs with option chain endpoints

**Participant-Level OI Data**
- FII/DII/Pro/Client category-wise F&O position data (T+1 lag from NSE)
- Daily FII index futures and options positions → institutional sentiment signals
- Sources: NSE participant-wise OI reports (automated scraping)

**Cross-Asset Feeds**
- USD/INR (RBI reference rate + forex broker feed)
- Brent Crude, US 10Y Treasury Yield, S&P 500 E-mini futures
- VIX India, CBOE VIX
- Sources: Yahoo Finance API (yfinance), Investing.com WebSocket, dedicated data vendors

**Derived Microstructure Metrics** (computed real-time from primary streams)
- VWAP (Volume-Weighted Average Price)
- Cumulative delta (buying vs selling volume)
- Tick-by-tick trade flow imbalance
- Kyle's lambda (price impact coefficient) on rolling 30-minute window

### Data Pipeline Architecture

```python
# Example: Real-time data ingestion framework
import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional
import numpy as np

class DataStream(Enum):
    ORDER_BOOK = "order_book"
    OPTION_CHAIN = "option_chain"
    PARTICIPANT_OI = "participant_oi"
    CROSS_ASSET = "cross_asset"

@dataclass
class MarketSnapshot:
    timestamp: datetime
    stream: DataStream
    underlying: str          # NIFTY / BANKNIFTY / FINNIFTY
    data: dict
    latency_ms: float        # ingestion latency tracking

class DataIngestionEngine:
    """
    Manages concurrent WebSocket connections to multiple data sources.
    Normalizes all incoming data into MarketSnapshot format.
    Publishes to internal Kafka/Redis stream for downstream consumers.
    """

    def __init__(self, config: dict):
        self.sources = config["data_sources"]
        self.buffer = asyncio.Queue(maxsize=10000)
        self.metrics = {"messages_processed": 0, "avg_latency_ms": 0.0}

    async def connect_all(self):
        """Open concurrent connections to all configured data sources."""
        tasks = [self._connect_source(src) for src in self.sources]
        await asyncio.gather(*tasks)

    async def _connect_source(self, source: dict):
        """
        Per-source connection handler with auto-reconnect.
        Normalizes raw messages into MarketSnapshot and pushes to buffer.
        """
        # Implementation: WebSocket connect, parse, normalize, enqueue
        pass

    async def consume(self):
        """Downstream consumers pull normalized snapshots from the buffer."""
        while True:
            snapshot = await self.buffer.get()
            yield snapshot
```

## Regime Classification Engine

### The Six Market Regimes

The core is a **Hidden Markov Model (HMM)** trained on 5 years of historical data, updated
daily. It classifies the market into one of six regimes:

| # | Regime | Characteristics | Optimal Strategies |
|---|--------|----------------|-------------------|
| 1 | **Trending Bull** | Sustained upward, rising volume, positive breadth | Long calls, bull call spreads, put credit spreads |
| 2 | **Trending Bear** | Sustained downward, rising volume, negative breadth | Long puts, bear put spreads, call credit spreads |
| 3 | **Range-Bound / Mean-Reverting** | Oscillation between support/resistance, declining volume | Iron condors, short strangles, butterflies |
| 4 | **Volatility Expansion** | IV rising, large intraday ranges, gap opens | Long straddles, long strangles, back spreads |
| 5 | **Volatility Compression** | IV falling, narrowing ranges, low volume | Short straddles, short strangles, iron butterflies |
| 6 | **Event-Driven** | Pre-announcement (RBI, SEBI, earnings, budget), vol surface distortion | Calendar spreads, ratio spreads, event-specific structures |

### HMM Implementation

```python
from hmmlearn import hmm
import numpy as np

class RegimeClassifier:
    """
    Hidden Markov Model for market regime classification.

    Observation features (computed from primary data):
    - 5-day return momentum
    - 20-day realized volatility (Yang-Zhang estimator)
    - IV percentile rank (252-day)
    - Volume ratio (current / 20-day average)
    - Advance-decline breadth ratio
    - Put-call ratio (OI-based)
    - Order book imbalance ratio
    """

    N_REGIMES = 6
    FEATURE_NAMES = [
        "return_momentum_5d",
        "realized_vol_20d",
        "iv_percentile_rank",
        "volume_ratio",
        "breadth_ratio",
        "pcr_oi",
        "order_book_imbalance",
    ]

    def __init__(self, n_iter=200, covariance_type="full"):
        self.model = hmm.GaussianHMM(
            n_components=self.N_REGIMES,
            covariance_type=covariance_type,
            n_iter=n_iter,
            random_state=42,
        )
        self.is_fitted = False
        self.regime_labels = [
            "trending_bull", "trending_bear", "range_bound",
            "vol_expansion", "vol_compression", "event_driven",
        ]

    def fit(self, historical_features: np.ndarray):
        """
        Train on 5 years of historical feature data.
        historical_features shape: (n_trading_days, n_features)
        """
        self.model.fit(historical_features)
        self.is_fitted = True

    def classify(self, current_features: np.ndarray) -> dict:
        """
        Returns current regime classification with transition probabilities.

        Output:
        {
            "current_regime": "range_bound",
            "regime_probabilities": {
                "trending_bull": 0.05,
                "trending_bear": 0.08,
                "range_bound": 0.62,
                "vol_expansion": 0.12,
                "vol_compression": 0.10,
                "event_driven": 0.03,
            },
            "transition_alert": False,  # True if top regime != current
            "confidence": 0.62,
        }
        """
        if not self.is_fitted:
            raise RuntimeError("Model must be fitted before classification")

        # Get state probabilities for latest observation
        log_prob, state_sequence = self.model.decode(
            current_features.reshape(1, -1), algorithm="viterbi"
        )
        posteriors = self.model.predict_proba(current_features.reshape(1, -1))[0]

        current_idx = int(state_sequence[-1])
        current_regime = self.regime_labels[current_idx]

        regime_probs = {
            label: float(prob)
            for label, prob in zip(self.regime_labels, posteriors)
        }

        # Transition alert: >60% probability of a different regime
        top_regime_idx = int(np.argmax(posteriors))
        transition_alert = (
            top_regime_idx != current_idx and posteriors[top_regime_idx] > 0.60
        )

        return {
            "current_regime": current_regime,
            "regime_probabilities": regime_probs,
            "transition_alert": transition_alert,
            "confidence": float(posteriors[current_idx]),
        }
```

### Daily Model Update Protocol

1. At market close, append today's feature vector to the training dataset
2. Refit the HMM with the expanded dataset (or use online learning variant)
3. Compare new transition matrix with previous — flag significant changes
4. Log regime classification accuracy against next-day realized regime

## IV Surface Engine

Construct a full IV surface every 3 seconds using the **SABR model** (Stochastic Alpha Beta
Rho), which captures vol smile shape, term structure, and dynamics simultaneously.

### Surface Analysis Outputs

| Output | Description | Trading Implication |
|--------|-------------|-------------------|
| **ATM IV Term Structure** | IV at-the-money across all active expiries | Steep upward → future vol expected; inverted → immediate event anxiety |
| **Skew Index** | 25-delta put IV minus 25-delta call IV, normalized by ATM IV | Rising skew → growing downside protection demand |
| **IV Percentile Rank** | Current ATM IV vs trailing 252-day distribution | <20th → cheap options (buy premium); >80th → expensive (sell premium) |
| **Surface Anomalies** | Strikes where observed IV deviates from fitted SABR surface | Institutional positioning signals at specific strikes |
| **RV-IV Divergence** | Gap between implied vol and realized vol (Yang-Zhang estimator) | Persistent IV > RV → edge for premium sellers |

### IV Surface Implementation

```python
import numpy as np
from scipy.optimize import minimize

class SABRSurface:
    """
    SABR model calibration for IV surface construction.

    Parameters:
    - alpha: initial volatility level
    - beta: CEV exponent (typically fixed at 0.5 or 1.0 for equity)
    - rho: correlation between spot and vol processes
    - nu: vol-of-vol (controls smile curvature)
    """

    def __init__(self, beta: float = 0.5):
        self.beta = beta
        self.params = {}  # keyed by expiry

    def calibrate_expiry(
        self, forward: float, strikes: np.ndarray,
        market_ivs: np.ndarray, time_to_expiry: float
    ) -> dict:
        """
        Calibrate SABR params (alpha, rho, nu) for a single expiry.
        Minimizes squared error between model IV and market IV.
        """
        def objective(params):
            alpha, rho, nu = params
            model_ivs = np.array([
                self._sabr_iv(forward, K, time_to_expiry, alpha, rho, nu)
                for K in strikes
            ])
            return np.sum((model_ivs - market_ivs) ** 2)

        # Bounds: alpha > 0, -1 < rho < 1, nu > 0
        result = minimize(
            objective,
            x0=[0.3, -0.2, 0.5],
            bounds=[(0.001, 5.0), (-0.999, 0.999), (0.001, 5.0)],
            method="L-BFGS-B",
        )

        alpha, rho, nu = result.x
        self.params[time_to_expiry] = {"alpha": alpha, "rho": rho, "nu": nu}
        return self.params[time_to_expiry]

    def _sabr_iv(self, F, K, T, alpha, rho, nu):
        """Hagan's SABR approximation formula for implied volatility."""
        if abs(F - K) < 1e-10:
            # ATM case
            term1 = alpha / (F ** (1 - self.beta))
            term2 = (
                ((1 - self.beta)**2 / 24) * (alpha**2 / F**(2 - 2*self.beta))
                + (rho * self.beta * nu * alpha) / (4 * F**(1 - self.beta))
                + (2 - 3 * rho**2) * nu**2 / 24
            )
            return term1 * (1 + term2 * T)

        # General case (Hagan formula)
        FK = F * K
        log_FK = np.log(F / K)
        z = (nu / alpha) * FK**((1 - self.beta) / 2) * log_FK
        x_z = np.log((np.sqrt(1 - 2*rho*z + z**2) + z - rho) / (1 - rho))

        prefix = alpha / (
            FK**((1 - self.beta) / 2)
            * (1 + (1 - self.beta)**2 / 24 * log_FK**2
               + (1 - self.beta)**4 / 1920 * log_FK**4)
        )

        body = z / x_z if abs(x_z) > 1e-10 else 1.0

        correction = 1 + (
            (1 - self.beta)**2 / 24 * alpha**2 / FK**(1 - self.beta)
            + rho * self.beta * nu * alpha / (4 * FK**((1 - self.beta) / 2))
            + (2 - 3 * rho**2) / 24 * nu**2
        ) * T

        return prefix * body * correction

    def detect_anomalies(
        self, strikes: np.ndarray, market_ivs: np.ndarray,
        model_ivs: np.ndarray, threshold_std: float = 2.0
    ) -> list[dict]:
        """
        Identify strikes where market IV deviates significantly from SABR fit.
        These anomalies often indicate institutional positioning.
        """
        residuals = market_ivs - model_ivs
        std_residual = np.std(residuals)
        anomalies = []
        for i, (strike, residual) in enumerate(zip(strikes, residuals)):
            if abs(residual) > threshold_std * std_residual:
                anomalies.append({
                    "strike": float(strike),
                    "market_iv": float(market_ivs[i]),
                    "model_iv": float(model_ivs[i]),
                    "deviation_std": float(residual / std_residual),
                    "signal": "overpriced" if residual > 0 else "underpriced",
                })
        return anomalies
```

## Institutional Flow Detection

Reverse-engineer probable institutional positioning from publicly available data using
statistical inference on observable market behavior.

### Detection Modules

**OI Build-Up Pattern Recognition**
Classify OI changes using the OI-price matrix:

| OI Change | Price Change | Classification |
|-----------|-------------|---------------|
| ↑ OI | ↑ Price | Long build-up (bullish) |
| ↑ OI | ↓ Price | Short build-up (bearish) |
| ↓ OI | ↑ Price | Short covering (bullish) |
| ↓ OI | ↓ Price | Long unwinding (bearish) |

Flag when OI at a specific strike increases >2 standard deviations from 20-day average daily
OI change while premium moves against the buyer → signals institutional writing.

**Max Pain Evolution Tracking**
- Compute max pain (strike minimizing option writers' aggregate loss) for current + next 3 expiries
- Track daily migration — steadily migrating max pain → directional institutional consensus

**Put-Call Ratio Decomposition**
Three separate PCR readings, each telling a different story:
- **OI-based PCR**: positioning (structural)
- **Volume-based PCR**: current activity (tactical)
- **Change-in-OI PCR**: marginal positioning (leading indicator)
- Divergences between them are powerful signals

**FII Index Derivatives Position Analysis**
- Track daily FII long/short ratios in index futures and options
- Rolling averages + extreme deviation alerts
- Historical: FII positioning at extremes (>70% long or >70% short) precedes reversals with
  ~65% probability within 5-7 sessions

## Alert Generation Protocol

### Three-Tier Alert System

**Tier 1 — Regime Transition Alert (CRITICAL)**
- Trigger: HMM assigns >60% probability to a regime different from current classification
- Action required: Reassess all open positions for compatibility with new regime
- Delivery: Push notification with audio alert

**Tier 2 — Anomaly Signal (ACTIONABLE)**
- Trigger: Unusual OI build-up, IV surface anomaly, cross-asset correlation break, FII extreme
- Action: Dashboard update with one-line summary
- Delivery: Real-time dashboard annotation

**Tier 3 — Context Update (INFORMATIONAL)**
- Trigger: Gradual shifts — IV percentile trending, skew flattening, RV-IV diverging
- Action: Daily morning briefing digest before market open
- Delivery: Pre-market summary report

## Technology Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| Data ingestion | asyncio + WebSockets | Real-time multi-source feeds |
| Time-series storage | TimescaleDB | Tick data, OHLCV, IV history |
| Regime model | hmmlearn (HMM) | Market state classification |
| IV surface | SciPy + custom SABR | Volatility surface fitting |
| Realized vol | Yang-Zhang estimator | Accurate RV computation |
| Streaming compute | Redis Streams / Kafka | Inter-agent pub/sub |
| API layer | FastAPI | Expose regime/IV/flow endpoints |
| Monitoring | Prometheus + Grafana | Agent health & latency tracking |

## Implementation Guide

### Step 1: Data Pipeline
Start with broker WebSocket API (Zerodha Kite Connect is well-documented). Capture option
chain snapshots every 3 seconds. Store in TimescaleDB with proper partitioning by date.

### Step 2: Feature Engineering
Compute all 7 HMM features from raw data. Use Yang-Zhang estimator for realized vol (more
accurate than close-to-close for intraday data). IV percentile rank requires 252 days of
ATM IV history.

### Step 3: Regime Model
Train HMM on 5 years of daily features. Validate with walk-forward testing — train on years
1-3, validate on year 4, test on year 5. Retrain daily at market close.

### Step 4: IV Surface
Calibrate SABR per expiry. Start with weekly + monthly expiries. Add anomaly detection once
surface is stable. Track skew velocity as a leading directional indicator.

### Step 5: Institutional Flow
Build OI build-up classifier. Implement max pain calculator. Decompose PCR into three
components. Add FII position tracking with extremes alerts.

### Step 6: Alert System
Implement three-tier alerts. Start conservative (fewer alerts) and tune thresholds based on
signal quality. Avoid alert fatigue — every alert should be actionable.
