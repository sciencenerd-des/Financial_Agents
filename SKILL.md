---
name: financial-market-agents
description: >
  Build and deploy a five-agent mesh for NSE F&O options trading — covering Perception
  (market regime detection, IV surface, institutional flow), Drafting (trade thesis & position
  architecture), Verification (pre-trade audit & post-trade attribution), Orchestration
  (portfolio-level strategy sequencing), and Translation (regulatory, research & risk
  communication). Use this skill whenever the user asks about building trading agents, options
  trading systems, market analysis automation, F&O strategy construction, portfolio risk
  management, IV surface analysis, institutional flow detection, regime classification, trade
  plan generation, Greeks calculation, position sizing, SEBI circular impact analysis, or any
  automated trading workflow for Indian equity derivatives. Also trigger when the user mentions
  NIFTY, BANKNIFTY, FINNIFTY options, agent mesh, trading bots, or market microstructure
  analysis. This skill provides deep blueprints — not toy examples — for production-grade
  financial agent systems.
---

# Financial Market Agents — NSE F&O Trading Mesh

## Overview

This skill implements a **five-agent mesh** designed for the NSE Futures & Options market
(NIFTY, BANKNIFTY, FINNIFTY). Each agent is a specialist that addresses a specific bandwidth
limitation human traders face:

| Agent | Core Function | Solves |
|-------|--------------|--------|
| **Perception** | Market regime detection, IV surface, institutional flow | "What kind of market am I in?" |
| **Drafting** | Trade thesis → executable position | "How do I structure this view?" |
| **Verification** | Pre-trade audit + post-trade attribution | "Is this plan sound? What went right/wrong?" |
| **Orchestrator** | Portfolio-level invariants & regime-based allocation | "How do all my positions work together?" |
| **Translation** | Regulatory, research & risk communication | "What does this SEBI circular mean for me?" |

## When to Use Each Agent

Read the appropriate reference file before building any agent:

- **Building a market scanner / regime detector / IV analyzer?**
  → Read `references/perception-agent.md`
- **Building a trade plan generator / position constructor / strategy selector?**
  → Read `references/drafting-agent.md`
- **Building a pre-trade auditor / P&L attribution system / risk checker?**
  → Read `references/verification-agent.md`
- **Building a portfolio manager / risk orchestrator / capital allocator?**
  → Read `references/orchestrator-agent.md`
- **Building a regulatory monitor / research translator / risk reporter?**
  → Read `references/translation-agent.md`

For the **full system architecture** showing how agents communicate, data flows, and the
recommended build sequence, read `references/system-architecture.md`.

## Quick-Start: Build Sequence

The agents are designed to be deployed incrementally. Each layer compounds value:

1. **Perception first** (standalone value) — read-only, risk-free, immediately useful
2. **Add Drafting** (biggest individual productivity gain) — converts alerts → trade plans
3. **Layer Verification** (trust layer) — independent audit before execution
4. **Deploy Orchestrator** (portfolio-level) — enforces invariants across all positions
5. **Complete with Translation** (communication) — bridges regulatory, research, humans

Each agent can run independently, but the mesh is super-additive: agents eliminate handoff
friction and make each other more effective.

## Technology Stack Summary

All agents share a common base:

- **Languages**: Python 3.11+ (primary), with NumPy/Pandas/SciPy for quantitative work
- **Pricing**: QuantLib (drafting) + custom Black-Scholes/Binomial (verification — independent)
- **Data Sources**: Broker APIs (Zerodha Kite, Angel SmartAPI, Groww), NSE feeds, Yahoo Finance
- **ML/Stats**: scikit-learn, hmmlearn (HMM), statsmodels, ARCH (GARCH models)
- **Storage**: TimescaleDB (time-series), PostgreSQL (relational), Redis (real-time state)
- **Messaging**: Apache Kafka / Redis Streams for inter-agent communication
- **Deployment**: Docker containers, FastAPI for agent APIs

## Core Design Principles

1. **Agents are specialists, not generalists** — each has a single, well-defined function
2. **Independent verification** — drafting and verification use *different* pricing implementations
3. **Regime-aware everything** — current market regime context flows into every decision
4. **Risk budgets are hard constraints** — no agent can override portfolio-level risk limits
5. **Human-in-the-loop** — agents advise and draft; humans approve and execute
6. **Data-driven self-knowledge** — post-trade attribution builds the trader's performance DNA

## Inter-Agent Communication Protocol

```
Perception ──(regime + IV surface + flow signals)──→ Drafting
Drafting ──(complete trade plan)──→ Verification
Verification ──(audit report: pass/fail/warnings)──→ Orchestrator
Orchestrator ──(approved plan + portfolio context)──→ Execution
Translation ←──(all agents)──→ Human stakeholders
```

Each message includes: timestamp, agent_id, message_type, confidence_score, and payload.
Agents communicate via structured JSON over Kafka topics or Redis streams.
