# Rollout and Hardening Checklist

## Rollout Stages

1. Backtest
- Replay historical market snapshots through Perception -> Drafting -> Verification -> Orchestrator.
- Measure plan validity, audit fail rates, and state-machine recovery.

2. Paper Trading
- Run all agents against live data with simulated execution only.
- Validate market-open latency budgets and workflow throughput.

3. Shadow Live
- Run against live market sessions with mandatory human approval for all actions.
- Compare human decisions vs system recommendations and track drift.

## Promotion Gates

- Schema validity for all event payloads >= 99.5%
- Drafting structured output validity >= 95%
- Workflow resume correctness for restart scenarios = 100%
- No approval bypass paths in orchestrator
- Provider timeout/failure paths tested

## Production Hardening

- Enable Redis Streams backend (`STREAM_BACKEND=redis_streams`)
- Enable SQL workflow repo (`USE_SQL_WORKFLOW_REPO=true`)
- Set key rotation policy for `ZAI_API_KEY`, `E2B_API_KEY`, `MEM0_API_KEY`, `GROWW_*`
- Configure Prometheus alerts for feed disconnect, workflow backlog, and adapter error rate
- Apply cost budgets for LLM, sandbox tasks, and memory calls
