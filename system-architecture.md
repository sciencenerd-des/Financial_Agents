# System Architecture: Five-Agent Mesh

## Table of Contents
1. [Agent Communication Protocol](#agent-communication-protocol)
2. [Data Flow Specification](#data-flow-specification)
3. [Technology Stack (Full)](#technology-stack)
4. [Build Sequence](#build-sequence)
5. [Deployment Architecture](#deployment-architecture)
6. [Configuration Templates](#configuration-templates)

---

## Agent Communication Protocol

### Message Format

All inter-agent communication uses structured JSON over Kafka topics or Redis Streams:

```json
{
    "message_id": "msg-uuid-v4",
    "timestamp": "2026-02-15T10:30:00.123+05:30",
    "source_agent": "perception",
    "target_agent": "drafting",
    "message_type": "regime_update",
    "priority": "critical",
    "confidence": 0.73,
    "payload": { ... },
    "correlation_id": "session-uuid"
}
```

### Topic/Stream Mapping

| Topic | Publisher | Subscribers | Content |
|-------|-----------|-------------|---------|
| `market.regime` | Perception | Drafting, Orchestrator, Translation | Regime classification + transition alerts |
| `market.iv_surface` | Perception | Drafting, Verification | SABR parameters, anomalies, skew |
| `market.flow` | Perception | Drafting, Orchestrator | Institutional flow signals, OI analysis |
| `trade.plan` | Drafting | Verification | Complete trade plans for audit |
| `trade.audit` | Verification | Orchestrator | Audit reports (pass/fail/warnings) |
| `portfolio.state` | Orchestrator | All agents | Real-time portfolio Greeks, positions, limits |
| `portfolio.adjustment` | Orchestrator | Drafting, Verification | Regime transition adjustment orders |
| `regulatory.alert` | Translation | All agents | SEBI circular impact assessments |
| `report.narrative` | Translation | (External delivery) | Portfolio narratives for stakeholders |

## Data Flow Specification

### Normal Trading Flow

```
1. Perception detects regime + builds IV surface + monitors flow
        │
        ▼
2. Trader provides intent (bias, risk budget, time horizon)
        │
        ▼
3. Drafting receives regime context (auto) + trader intent
   → Constructs complete trade plan
        │
        ▼
4. Verification audits plan across 7 dimensions
   → Produces audit report
        │
        ▼
5. Orchestrator checks portfolio invariants
   → Approves/blocks/adjusts
        │
        ▼
6. Trader reviews and executes (human-in-the-loop)
        │
        ▼
7. [After close] Verification runs P&L attribution
   → Updates trader performance DNA
```

### Regime Transition Flow

```
1. Perception detects regime transition (>60% probability)
   → Publishes Tier 1 alert on market.regime
        │
        ▼
2. Orchestrator receives alert → triggers adjustment protocol
   Phase 1 (0-15 min): Risk reduction — close incompatible positions
   Phase 2 (15-60 min): Rebalancing — hedge surviving positions
   Phase 3 (1-4 hr): Redeployment — new positions for new regime
        │
        ▼
3. Each Phase 3 position flows through Drafting → Verification → Approval
        │
        ▼
4. Translation generates narrative update for stakeholders
```

### Regulatory Impact Flow

```
1. Translation detects new SEBI circular
   → Generates three-part impact assessment
        │
        ├──→ Position Impact → Orchestrator (check current positions)
        ├──→ Strategy Impact → Drafting (update strategy constraints)
        └──→ System Updates → All agents (parameter changes)
```

## Technology Stack

### Shared Infrastructure

| Component | Technology | Purpose |
|-----------|-----------|---------|
| **Language** | Python 3.11+ | All agents |
| **Quantitative** | NumPy, Pandas, SciPy | Core numerical computing |
| **Time-series DB** | TimescaleDB | Tick data, OHLCV, IV history |
| **Relational DB** | PostgreSQL | Trades, attributions, config |
| **Cache/State** | Redis | Real-time portfolio state, regime, alerts |
| **Messaging** | Apache Kafka or Redis Streams | Inter-agent pub/sub |
| **API** | FastAPI | Agent HTTP endpoints |
| **Containerization** | Docker + Docker Compose | Local dev and deployment |
| **Monitoring** | Prometheus + Grafana | Agent health, latency, throughput |

### Agent-Specific Libraries

| Agent | Libraries |
|-------|-----------|
| **Perception** | hmmlearn (HMM), ARCH (GARCH), statsmodels, scikit-learn |
| **Drafting** | QuantLib (pricing), py_vollib (vol calculations) |
| **Verification** | Custom BS/Binomial pricer (independent from QuantLib) |
| **Orchestrator** | Redis (state management), APScheduler (scheduled tasks) |
| **Translation** | LLM API (Claude/GPT for NLP), BeautifulSoup (SEBI scraping) |

### Data Sources

| Source | API | Data |
|--------|-----|------|
| Zerodha Kite Connect | WebSocket + REST | L2 order book, option chains, trades |
| Angel SmartAPI | WebSocket + REST | Alternative broker feed |
| Groww API | REST | Option chain snapshots |
| NSE bhav copy | File download (daily) | EOD OI, volume, settlement |
| NSE participant OI | File download (daily) | FII/DII/Pro/Client positions |
| Yahoo Finance (yfinance) | REST | Cross-asset feeds, historical data |
| SEBI website | Web scraping | Circulars, notifications |

## Build Sequence

### Month 1-3: Perception Agent (Standalone)

**Goal**: Read-only market intelligence. No trading decisions. Build organizational trust.

Deliverables:
- Data ingestion pipeline (broker WebSocket → TimescaleDB)
- Regime classifier (HMM trained on 5 years of data)
- IV surface engine (SABR calibration, anomaly detection)
- Institutional flow detector (OI patterns, max pain, PCR decomposition)
- Three-tier alert system
- Dashboard (Grafana or custom web UI)

**Validation**: Run alongside manual trading for 1-3 months. Track signal quality.

### Month 3-6: Add Drafting Agent

**Goal**: Convert Perception alerts into executable trade plans.

Deliverables:
- Strategy selection engine (bias × regime × horizon → strategy)
- Strike selection algorithm (delta-based, IV skew, liquidity filtered)
- Position sizing (modified Kelly + portfolio heat check)
- Trade plan generator (complete 6-section output)
- Integration with Perception (auto-feed regime context)

**Validation**: Generate plans for every signal. Compare with manual trade construction.

### Month 6-9: Layer Verification Agent

**Goal**: Independent audit before execution. Post-trade attribution.

Deliverables:
- Independent pricer (custom BS/Binomial, separate from QuantLib)
- Seven-dimension audit pipeline
- Stress testing engine
- Post-trade P&L attribution (5-component decomposition)
- Performance DNA dashboard

**Validation**: Run audits on all historical trade plans. Measure false-positive/negative rates.

### Month 9-12: Deploy Orchestrator Agent

**Goal**: Portfolio-level coordination and risk management.

Deliverables:
- Portfolio state manager (real-time Greeks aggregation)
- Five invariant enforcement layer
- Regime-based allocation engine
- Three-phase adjustment protocol
- Daily portfolio reporting

**Validation**: Backtest adjustment protocol against historical regime transitions.

### Month 12-18: Complete with Translation Agent

**Goal**: Close communication gaps — regulatory, research, stakeholder.

Deliverables:
- SEBI circular monitor and impact assessor
- Research paper translation pipeline
- Multi-audience narrative generator
- Multi-channel delivery (dashboard, email, push, PDF)

## Deployment Architecture

### Local Development

```yaml
# docker-compose.yml (simplified)
services:
  timescaledb:
    image: timescale/timescaledb:latest-pg16
    ports: ["5432:5432"]

  redis:
    image: redis:7-alpine
    ports: ["6379:6379"]

  kafka:
    image: confluentinc/cp-kafka:7.5.0
    ports: ["9092:9092"]

  perception:
    build: ./agents/perception
    depends_on: [timescaledb, redis, kafka]
    environment:
      BROKER_API_KEY: ${BROKER_API_KEY}

  drafting:
    build: ./agents/drafting
    depends_on: [redis, kafka]

  verification:
    build: ./agents/verification
    depends_on: [redis, kafka]

  orchestrator:
    build: ./agents/orchestrator
    depends_on: [redis, kafka, timescaledb]

  translation:
    build: ./agents/translation
    depends_on: [redis, kafka]

  grafana:
    image: grafana/grafana:latest
    ports: ["3000:3000"]
```

### Project Structure

```
financial-market-agents/
├── agents/
│   ├── perception/
│   │   ├── Dockerfile
│   │   ├── main.py
│   │   ├── regime_classifier.py
│   │   ├── iv_surface.py
│   │   ├── flow_detector.py
│   │   ├── alert_engine.py
│   │   └── tests/
│   ├── drafting/
│   │   ├── Dockerfile
│   │   ├── main.py
│   │   ├── strategy_selector.py
│   │   ├── strike_selector.py
│   │   ├── position_sizer.py
│   │   ├── plan_generator.py
│   │   └── tests/
│   ├── verification/
│   │   ├── Dockerfile
│   │   ├── main.py
│   │   ├── independent_pricer.py
│   │   ├── audit_pipeline.py
│   │   ├── stress_tester.py
│   │   ├── attribution.py
│   │   └── tests/
│   ├── orchestrator/
│   │   ├── Dockerfile
│   │   ├── main.py
│   │   ├── portfolio_state.py
│   │   ├── invariant_checker.py
│   │   ├── allocation_engine.py
│   │   ├── adjustment_protocol.py
│   │   └── tests/
│   └── translation/
│       ├── Dockerfile
│       ├── main.py
│       ├── regulatory_monitor.py
│       ├── research_translator.py
│       ├── narrative_generator.py
│       └── tests/
├── shared/
│   ├── messaging.py          # Kafka/Redis stream helpers
│   ├── models.py             # Shared data models
│   ├── config.py             # Configuration management
│   └── utils.py              # Common utilities
├── infra/
│   ├── docker-compose.yml
│   └── grafana/
│       └── dashboards/
├── data/
│   ├── historical/           # Training data for HMM
│   └── backtest/             # Backtesting datasets
└── docs/
    └── api/                  # Agent API documentation
```

## Configuration Templates

### Agent Configuration (example: perception)

```yaml
# agents/perception/config.yaml
agent:
  name: perception
  version: "1.0.0"

data_sources:
  broker:
    provider: kite_connect
    api_key: ${BROKER_API_KEY}
    api_secret: ${BROKER_API_SECRET}
    instruments:
      - NIFTY
      - BANKNIFTY
      - FINNIFTY
  cross_asset:
    provider: yfinance
    symbols:
      - USDINR=X
      - CL=F
      - ^TNX
      - ES=F
      - ^INDIAVIX
      - ^VIX

regime:
  model: gaussian_hmm
  n_regimes: 6
  features:
    - return_momentum_5d
    - realized_vol_20d
    - iv_percentile_rank
    - volume_ratio
    - breadth_ratio
    - pcr_oi
    - order_book_imbalance
  retrain_schedule: daily_close
  history_years: 5

iv_surface:
  model: sabr
  beta: 0.5
  update_interval_seconds: 3
  anomaly_threshold_std: 2.0

alerts:
  tier1_threshold: 0.60  # regime transition probability
  tier2_threshold: 2.0   # standard deviations for anomalies
  delivery:
    tier1: [push_notification, dashboard, audio]
    tier2: [dashboard]
    tier3: [morning_digest]

messaging:
  backend: redis_streams  # or kafka
  topics:
    regime: market.regime
    iv_surface: market.iv_surface
    flow: market.flow
```

### Risk Limits Configuration

```yaml
# config/risk_limits.yaml
portfolio:
  max_net_delta: 1500           # NIFTY-equivalent points
  max_net_vega_pct: 0.03        # % of total capital
  max_margin_utilization: 0.65  # % of available capital
  max_strategy_concentration: 0.40  # % of risk budget per type
  daily_loss_stop_pct: 0.02     # % of capital
  max_single_position_risk: 0.05  # % of total capital

position:
  min_liquidity_oi: 100000      # minimum open interest (NIFTY)
  max_bid_ask_spread_pct: 0.02  # max 2% of premium
  max_order_book_levels: 3      # max levels to cross for fill

sizing:
  kelly_fraction: 0.25          # fractional Kelly (0.25 to 0.5)
  max_portfolio_heat: 0.60      # max existing risk budget utilization
```
