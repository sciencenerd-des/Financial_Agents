from __future__ import annotations

from fastapi.testclient import TestClient

from gateway.main import app


client = TestClient(app)


def test_required_endpoints_flow() -> None:
    health = client.get("/healthz")
    assert health.status_code == 200

    perception = client.post(
        "/v1/agents/perception/evaluate",
        json={"symbols": ["NIFTY"], "timeframe": "intraday"},
    )
    assert perception.status_code == 200
    correlation_id = perception.json()["correlation_id"]

    drafting = client.post(
        "/v1/agents/drafting/plan",
        json={
            "symbol": "NIFTY",
            "bias": "bullish",
            "time_horizon": "intraday",
            "risk_budget": 10000,
            "intent": "Momentum continuation",
            "correlation_id": correlation_id,
            "regime_context": perception.json()["regime_event"]["payload"],
        },
    )
    assert drafting.status_code == 200

    verification = client.post(
        "/v1/agents/verification/audit",
        json={
            "trade_plan": drafting.json()["trade_plan"],
            "correlation_id": correlation_id,
        },
    )
    assert verification.status_code == 200

    decide = client.post(
        "/v1/agents/orchestrator/decide",
        json={
            "trade_plan": drafting.json()["trade_plan"],
            "audit": verification.json()["audit"],
            "correlation_id": correlation_id,
        },
    )
    assert decide.status_code == 200

    decision = decide.json()
    assert decision["workflow_id"]

    if decision["approval_required"]:
        approve = client.post(
            f"/v1/workflows/{decision['workflow_id']}/approve",
            json={"approve": True, "approval_token": decision["approval_token"]},
        )
        assert approve.status_code == 200

    workflow = client.get(f"/v1/workflows/{decision['workflow_id']}")
    assert workflow.status_code == 200

    translation = client.post(
        "/v1/agents/translation/narrate",
        json={
            "audience": "risk",
            "correlation_id": correlation_id,
            "context": {"workflow": workflow.json()},
        },
    )
    assert translation.status_code == 200
