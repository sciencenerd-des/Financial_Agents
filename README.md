# Financial Agents

Python-first, event-driven, five-agent mesh for market perception, drafting, verification, orchestration, and translation.

## Services

- `gateway`: unified API exposing required v1 endpoints
- `agents/perception`: market regime + volatility + flow output
- `agents/drafting`: trade plan generation via GLM-5
- `agents/verification`: independent risk and policy audit
- `agents/orchestrator`: workflow control + approval gating
- `agents/translation`: stakeholder narrative generation

## Quick Start

1. Copy `.env.example` to `.env` and fill keys.
2. Start stack: `docker compose -f infra/docker-compose.yml up --build`.
3. Unified API is exposed by `gateway` on `http://localhost:8000`.

## Required Env Keys

- `ZAI_API_KEY`
- `E2B_API_KEY`
- `MEM0_API_KEY`
- `GROWW_API_KEY`
- `GROWW_ACCESS_TOKEN` or (`GROWW_API_SECRET` / `GROWW_TOTP`)

## Groww Integration

This project uses the official Groww Trade API Python SDK (`growwapi`), not public Groww endpoints.

To refresh token via SDK:

```bash
python scripts/groww_refresh_token.py --api-key "$GROWW_API_KEY" --secret "$GROWW_API_SECRET"
```

## Optional Zerodha Kite CLI (local, read-only)

Retrieve a private one-shot market snapshot using the official Kite CLI,
without changing Groww or connecting account data to the existing agent
workflow:

```bash
python -m shared.adapters.kite_cli "NSE:NIFTY 50" "NSE:NIFTY BANK"
```

Authenticate manually in Kite first. See [setup, data quality and safety](docs/kite-cli-readonly.md).
This is a quote-only adapter, not a trading API, option chain, or public market-data feed.

## Test

```bash
pip install -e .[dev]
pytest
```

## Full Pre-Market Workflow (Real Z.AI)

```bash
python scripts/run_premarket_workflow.py --capital 2000 --per-strategy-timeout 120
```

This runs:
- Perception -> Drafting -> Verification -> Orchestrator -> Translation
- 7 intraday strategy trials
- Option contract tradability pass (spread/volume/OI) when Groww returns populated strikes

## Added Process Workflows (Real Z.AI)

These are grounded-only workflows based on your prompt formats and use only provided input text.

### 1) Live Referee

```bash
python scripts/run_process_workflow.py live-referee --input-file /absolute/path/to/live_snapshot.txt
```

### 2) Journal Automation

```bash
python scripts/run_process_workflow.py journal --input-file /absolute/path/to/trade_entry.txt
```

### 3) Weekly Review

```bash
python scripts/run_process_workflow.py weekly-review --input-file /absolute/path/to/weekly_trades.csv
```

Notes:
- Output format defaults to two sections: `A) JSON` and `B) Human Brief`.
- Use `--format json` for machine-readable output.
- If required fields are missing, workflow returns `status=INSUFFICIENT_DATA`.
