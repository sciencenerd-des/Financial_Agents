from __future__ import annotations

import pytest
from pydantic import ValidationError

from shared.contracts import EventEnvelope, TradePlanPayload


def test_event_envelope_validates_topic_and_confidence() -> None:
    event = EventEnvelope(
        source_agent="perception",
        target_agent="drafting",
        topic="market.regime",
        correlation_id="corr-1",
        confidence=0.8,
        payload={"regime": "transition"},
    )
    assert event.schema_version == "v1"


def test_event_envelope_rejects_invalid_topic() -> None:
    with pytest.raises(ValidationError):
        EventEnvelope(
            source_agent="perception",
            target_agent="drafting",
            topic="invalid.topic",
            correlation_id="corr-2",
            confidence=0.7,
            payload={},
        )


def test_trade_plan_contract_is_strict() -> None:
    with pytest.raises(ValidationError):
        TradePlanPayload(
            symbol="NIFTY",
            bias="bullish",
            strategy="vertical",
            time_horizon="intraday",
            risk_budget=10000,
            entry_conditions=["c1"],
            exit_conditions=["c2"],
            legs=[{"action": "buy", "instrument": "call", "quantity": 50}],
            max_loss=8000,
            expected_return=12000,
            confidence=0.7,
            rationale="test",
            extra_field="not_allowed",
        )
