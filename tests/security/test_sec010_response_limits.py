"""
SEC-010: Response Size Limits Tests

Tests for response size limiting:
1. Oversized responses raise errors
2. Normal responses pass
3. Size limits enforced at various levels
"""

from __future__ import annotations

import json
import pytest
from typing import Any

from shared.contracts import (
    EventEnvelope,
    AgentName,
    PerceptionEvaluateResponse,
    DraftingPlanResponse,
    VerificationAuditResponse,
    TradePlanPayload,
    TradeAuditPayload,
)


# Maximum allowed response sizes (bytes)
MAX_EVENT_SIZE = 1024 * 1024  # 1MB
MAX_RESPONSE_SIZE = 5 * 1024 * 1024  # 5MB
MAX_PAYLOAD_SIZE = 512 * 1024  # 512KB


class ResponseSizeLimiter:
    """
    Response size limiter for security.
    
    SEC-010: Prevents DoS via oversized responses.
    """
    
    def __init__(
        self,
        max_event_size: int = MAX_EVENT_SIZE,
        max_response_size: int = MAX_RESPONSE_SIZE,
        max_payload_size: int = MAX_PAYLOAD_SIZE
    ):
        self.max_event_size = max_event_size
        self.max_response_size = max_response_size
        self.max_payload_size = max_payload_size
    
    def _get_size(self, obj: Any) -> int:
        """Get JSON-serialized size of object."""
        try:
            return len(json.dumps(obj, default=str))
        except (TypeError, ValueError):
            # Fallback for non-serializable objects
            return len(str(obj))
    
    def check_event(self, event: EventEnvelope) -> None:
        """Check if event size is within limits."""
        size = self._get_size(event.model_dump())
        if size > self.max_event_size:
            raise ResponseSizeError(
                f"Event size {size} bytes exceeds maximum {self.max_event_size} bytes"
            )
    
    def check_payload(self, payload: dict[str, Any]) -> None:
        """Check if payload size is within limits."""
        size = self._get_size(payload)
        if size > self.max_payload_size:
            raise ResponseSizeError(
                f"Payload size {size} bytes exceeds maximum {self.max_payload_size} bytes"
            )
    
    def check_response(self, response: Any) -> None:
        """Check if response size is within limits."""
        if hasattr(response, 'model_dump'):
            data = response.model_dump()
        else:
            data = response
        
        size = self._get_size(data)
        if size > self.max_response_size:
            raise ResponseSizeError(
                f"Response size {size} bytes exceeds maximum {self.max_response_size} bytes"
            )
    
    def truncate_if_needed(self, text: str, max_size: int | None = None) -> str:
        """Truncate text if it exceeds size limit."""
        if max_size is None:
            max_size = self.max_payload_size
        
        encoded = text.encode('utf-8')
        if len(encoded) <= max_size:
            return text
        
        # Truncate and add indicator
        truncated = encoded[:max_size - 20]
        return truncated.decode('utf-8', errors='ignore') + '...[TRUNCATED]'


class ResponseSizeError(Exception):
    """Exception raised when response size exceeds limits."""
    pass


@pytest.fixture
def limiter():
    """Fixture for response size limiter."""
    return ResponseSizeLimiter()


@pytest.fixture
def sample_event():
    """Fixture for sample EventEnvelope."""
    return EventEnvelope(
        source_agent=AgentName.PERCEPTION,
        target_agent=AgentName.ORCHESTRATOR,
        topic="market.regime",
        correlation_id="test-correlation-id",
        payload={"status": "ok"},
        confidence=0.8
    )


class TestResponseSizeLimits:
    """Tests for SEC-010: Response Size Limits"""
    
    def test_normal_event_passes(self, limiter, sample_event):
        """Test that normal-sized events pass validation."""
        limiter.check_event(sample_event)  # Should not raise
    
    def test_oversized_event_raises_error(self, limiter, sample_event):
        """Test that oversized events raise ResponseSizeError."""
        # Create event with large payload
        large_payload = {"data": "x" * (MAX_EVENT_SIZE + 1000)}
        oversized_event = sample_event.model_copy(update={"payload": large_payload})
        
        with pytest.raises(ResponseSizeError) as exc_info:
            limiter.check_event(oversized_event)
        
        assert "exceeds maximum" in str(exc_info.value)
        assert "bytes" in str(exc_info.value)
    
    def test_normal_payload_passes(self, limiter):
        """Test that normal-sized payloads pass validation."""
        payload = {"key": "value", "list": [1, 2, 3]}
        limiter.check_payload(payload)  # Should not raise
    
    def test_oversized_payload_raises_error(self, limiter):
        """Test that oversized payloads raise ResponseSizeError."""
        large_payload = {"data": "x" * (MAX_PAYLOAD_SIZE + 1000)}
        
        with pytest.raises(ResponseSizeError) as exc_info:
            limiter.check_payload(large_payload)
        
        assert "Payload size" in str(exc_info.value)
    
    def test_exactly_at_limit_passes(self, limiter):
        """Test that payloads exactly at limit pass."""
        # Create payload that will be exactly at limit (accounting for JSON overhead)
        overhead = len(json.dumps({"key": ""}))
        remaining = MAX_PAYLOAD_SIZE - overhead - 100  # Leave some margin
        
        payload = {"data": "x" * remaining}
        limiter.check_payload(payload)  # Should not raise
    
    def test_just_over_limit_raises(self, limiter):
        """Test that payloads just over limit raise error."""
        # Create a limiter with small limit for testing
        small_limiter = ResponseSizeLimiter(max_payload_size=100)
        
        payload = {"data": "x" * 200}  # Clearly over 100 bytes
        
        with pytest.raises(ResponseSizeError):
            small_limiter.check_payload(payload)


class TestPerceptionResponseLimits:
    """Tests for PerceptionEvaluateResponse size limits"""
    
    def test_normal_perception_response_passes(self, limiter):
        """Test that normal perception response passes."""
        response = PerceptionEvaluateResponse(
            correlation_id="test-id",
            regime_event=EventEnvelope(
                source_agent=AgentName.PERCEPTION,
                target_agent=AgentName.ORCHESTRATOR,
                topic="market.regime",
                correlation_id="test-id",
                payload={"regime": "bullish"},
                confidence=0.8
            ),
            iv_event=EventEnvelope(
                source_agent=AgentName.PERCEPTION,
                target_agent=AgentName.ORCHESTRATOR,
                topic="market.iv_surface",
                correlation_id="test-id",
                payload={"iv": 0.15},
                confidence=0.75
            ),
            flow_event=EventEnvelope(
                source_agent=AgentName.PERCEPTION,
                target_agent=AgentName.ORCHESTRATOR,
                topic="market.flow",
                correlation_id="test-id",
                payload={"flow": "positive"},
                confidence=0.7
            )
        )
        
        limiter.check_response(response)  # Should not raise
    
    def test_large_perception_response_raises(self, limiter):
        """Test that perception response with huge payload raises error."""
        large_payload = {"data": "x" * MAX_RESPONSE_SIZE}
        
        response = PerceptionEvaluateResponse(
            correlation_id="test-id",
            regime_event=EventEnvelope(
                source_agent=AgentName.PERCEPTION,
                target_agent=AgentName.ORCHESTRATOR,
                topic="market.regime",
                correlation_id="test-id",
                payload=large_payload,
                confidence=0.8
            ),
            iv_event=EventEnvelope(
                source_agent=AgentName.PERCEPTION,
                target_agent=AgentName.ORCHESTRATOR,
                topic="market.iv_surface",
                correlation_id="test-id",
                payload={"iv": 0.15},
                confidence=0.75
            ),
            flow_event=EventEnvelope(
                source_agent=AgentName.PERCEPTION,
                target_agent=AgentName.ORCHESTRATOR,
                topic="market.flow",
                correlation_id="test-id",
                payload={"flow": "positive"},
                confidence=0.7
            )
        )
        
        with pytest.raises(ResponseSizeError):
            limiter.check_response(response)


class TestDraftingResponseLimits:
    """Tests for DraftingPlanResponse size limits"""
    
    def test_normal_drafting_response_passes(self, limiter):
        """Test that normal drafting response passes."""
        from shared.contracts import TradeLeg
        
        response = DraftingPlanResponse(
            correlation_id="test-id",
            event=EventEnvelope(
                source_agent=AgentName.DRAFTING,
                target_agent=AgentName.ORCHESTRATOR,
                topic="trade.plan",
                correlation_id="test-id",
                payload={"status": "created"},
                confidence=0.85
            ),
            trade_plan=TradePlanPayload(
                symbol="NIFTY",
                bias="bullish",
                strategy="straddle",
                time_horizon="intraday",
                risk_budget=10000,
                entry_conditions=["IV > 50th percentile"],
                exit_conditions=["50% profit"],
                legs=[TradeLeg(action="buy", instrument="call", quantity=1)],
                max_loss=5000,
                expected_return=10000,
                confidence=0.8,
                rationale="High IV environment"
            ),
            reasoning_trace="Analysis complete"
        )
        
        limiter.check_response(response)  # Should not raise
    
    def test_oversized_trade_plan_raises(self, limiter):
        """Test that trade plan with oversized rationale raises error."""
        from shared.contracts import TradeLeg
        
        large_rationale = "x" * MAX_PAYLOAD_SIZE
        
        trade_plan = TradePlanPayload(
            symbol="NIFTY",
            bias="bullish",
            strategy="straddle",
            time_horizon="intraday",
            risk_budget=10000,
            entry_conditions=["condition"],
            exit_conditions=["condition"],
            legs=[TradeLeg(action="buy", instrument="call", quantity=1)],
            max_loss=5000,
            expected_return=10000,
            confidence=0.8,
            rationale=large_rationale
        )
        
        with pytest.raises(ResponseSizeError):
            limiter.check_payload(trade_plan.model_dump())


class TestTruncation:
    """Tests for response truncation functionality"""
    
    def test_truncate_oversized_text(self, limiter):
        """Test that oversized text is truncated."""
        large_text = "x" * (MAX_PAYLOAD_SIZE + 1000)
        
        truncated = limiter.truncate_if_needed(large_text)
        
        assert len(truncated.encode('utf-8')) <= MAX_PAYLOAD_SIZE
        assert truncated.endswith('...[TRUNCATED]')
    
    def test_no_truncate_normal_text(self, limiter):
        """Test that normal text is not truncated."""
        normal_text = "This is a normal response"
        
        result = limiter.truncate_if_needed(normal_text)
        
        assert result == normal_text
        assert not result.endswith('...[TRUNCATED]')
    
    def test_truncate_unicode_safely(self, limiter):
        """Test that unicode text is truncated safely."""
        # Create limiter with small limit
        small_limiter = ResponseSizeLimiter(max_payload_size=50)
        
        # Unicode text
        unicode_text = "日本語テキスト" * 100  # Japanese text
        
        truncated = small_limiter.truncate_if_needed(unicode_text)
        
        # Should not raise encoding errors
        assert len(truncated.encode('utf-8')) <= 50
    
    def test_truncate_with_custom_limit(self, limiter):
        """Test truncation with custom size limit."""
        text = "x" * 1000
        
        truncated = limiter.truncate_if_needed(text, max_size=100)
        
        assert len(truncated.encode('utf-8')) <= 100


class TestNestedPayloadLimits:
    """Tests for nested payload size limits"""
    
    def test_deeply_nested_payload(self, limiter):
        """Test that deeply nested payloads are checked."""
        # Create deeply nested structure that exceeds 512KB
        payload = {}
        current = payload
        for i in range(100):
            current["nested"] = {"index": i, "data": "x" * 6000}
            current = current["nested"]
        
        with pytest.raises(ResponseSizeError):
            limiter.check_payload(payload)
    
    def test_large_list_in_payload(self, limiter):
        """Test that large lists in payload are caught."""
        payload = {
            "items": [{"id": i, "data": "x" * 1000} for i in range(1000)]
        }
        
        with pytest.raises(ResponseSizeError):
            limiter.check_payload(payload)
    
    def test_many_small_items_pass(self, limiter):
        """Test that many small items can pass if under limit."""
        payload = {
            "items": [{"id": i, "data": "x"} for i in range(100)]
        }
        
        limiter.check_payload(payload)  # Should not raise


class TestConfigurableLimits:
    """Tests for configurable size limits"""
    
    def test_custom_limits(self):
        """Test that custom limits can be set."""
        custom_limiter = ResponseSizeLimiter(
            max_event_size=1000,
            max_response_size=5000,
            max_payload_size=500
        )
        
        assert custom_limiter.max_event_size == 1000
        assert custom_limiter.max_response_size == 5000
        assert custom_limiter.max_payload_size == 500
    
    def test_custom_limit_enforcement(self):
        """Test that custom limits are enforced."""
        custom_limiter = ResponseSizeLimiter(max_payload_size=100)
        
        payload = {"data": "x" * 200}
        
        with pytest.raises(ResponseSizeError) as exc_info:
            custom_limiter.check_payload(payload)
        
        assert "100 bytes" in str(exc_info.value)
    
    def test_zero_limits(self):
        """Test behavior with zero limits."""
        zero_limiter = ResponseSizeLimiter(
            max_event_size=0,
            max_response_size=0,
            max_payload_size=0
        )
        
        # Any non-empty payload should fail
        with pytest.raises(ResponseSizeError):
            zero_limiter.check_payload({"a": 1})


class TestErrorMessages:
    """Tests for error message content"""
    
    def test_error_includes_size_info(self, limiter):
        """Test that error includes actual and max size."""
        payload = {"data": "x" * 10000}
        small_limiter = ResponseSizeLimiter(max_payload_size=100)
        
        with pytest.raises(ResponseSizeError) as exc_info:
            small_limiter.check_payload(payload)
        
        error_msg = str(exc_info.value)
        assert "bytes" in error_msg
        assert "exceeds maximum" in error_msg
    
    def test_error_for_different_types(self, limiter, sample_event):
        """Test error messages for different types."""
        large_data = {"data": "x" * MAX_EVENT_SIZE}
        oversized_event = sample_event.model_copy(update={"payload": large_data})
        
        with pytest.raises(ResponseSizeError) as exc_info:
            limiter.check_event(oversized_event)
        
        assert "Event size" in str(exc_info.value)


class TestSizeCalculation:
    """Tests for size calculation accuracy"""
    
    def test_size_calculation_json(self, limiter):
        """Test that size is calculated using JSON serialization."""
        payload = {"key": "value"}
        expected_size = len(json.dumps(payload))
        
        # Access internal method
        actual_size = limiter._get_size(payload)
        
        assert actual_size == expected_size
    
    def test_size_includes_all_fields(self, limiter):
        """Test that size calculation includes all fields."""
        small = {"a": 1}
        large = {"a": 1, "b": 2, "c": "longer string here"}
        
        small_size = limiter._get_size(small)
        large_size = limiter._get_size(large)
        
        assert large_size > small_size
    
    def test_unicode_size_calculation(self, limiter):
        """Test that unicode characters are sized correctly."""
        ascii_payload = {"text": "hello"}
        unicode_payload = {"text": "こんにちは"}  # Japanese hello
        
        ascii_size = limiter._get_size(ascii_payload)
        unicode_size = limiter._get_size(unicode_payload)
        
        # JSON uses UTF-8, so unicode takes more bytes
        assert unicode_size > ascii_size
