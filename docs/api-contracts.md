# API Contracts (v1)

## Event Envelope

All published events conform to `EventEnvelope` in `/shared/contracts.py`.

Fields:
- `event_id`
- `timestamp`
- `source_agent`
- `target_agent`
- `topic`
- `correlation_id`
- `confidence`
- `priority`
- `payload`
- `schema_version` (`v1`)

## Topics

- `market.regime`
- `market.iv_surface`
- `market.flow`
- `trade.plan`
- `trade.audit`
- `portfolio.state`
- `portfolio.adjustment`
- `report.narrative`

## HTTP Endpoints

- `POST /v1/agents/perception/evaluate`
- `POST /v1/agents/drafting/plan`
- `POST /v1/agents/verification/audit`
- `POST /v1/agents/orchestrator/decide`
- `POST /v1/agents/translation/narrate`
- `POST /v1/workflows/start`
- `POST /v1/workflows/{id}/approve`
- `GET /v1/workflows/{id}`
- `GET /healthz`

## Memory Namespaces

- Private: `mem/{agent}/{entity_id}`
- Shared: `mem/shared/{entity_id}`

Metadata fields:
- `agent`
- `symbol`
- `strategy`
- `timeframe`
- `confidence`
- `ttl`
