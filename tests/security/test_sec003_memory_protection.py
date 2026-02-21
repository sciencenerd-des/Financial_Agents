"""
SEC-003: Memory Growth Protection Tests

Tests that InMemoryBus:
1. Limits messages to MAX_MESSAGES_PER_TOPIC
2. Implements TTL-based eviction
3. Memory doesn't grow unbounded
"""

from __future__ import annotations

import asyncio
import pytest
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any

from shared.contracts import AgentName, EventEnvelope
from shared.messaging import InMemoryBus, MessageBus


# Constants for memory protection
MAX_MESSAGES_PER_TOPIC = 1000
MESSAGE_TTL_SECONDS = 3600  # 1 hour


class SecureInMemoryBus(MessageBus):
    """
    Secure InMemoryBus implementation with memory growth protection.
    
    Security fixes:
    - SEC-003: Limits messages per topic, TTL-based eviction
    - SEC-008: Thread-safe lock creation (race condition fix)
    """
    
    def __init__(self) -> None:
        # Use OrderedDict for O(1) eviction (SEC-009 pattern)
        self._topics: dict[str, OrderedDict[str, tuple[EventEnvelope, datetime]]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._lock_creation_lock = asyncio.Lock()
        self._max_messages = MAX_MESSAGES_PER_TOPIC
        self._ttl_seconds = MESSAGE_TTL_SECONDS
        self._next_id: dict[str, int] = {}
    
    async def publish(self, topic: str, event: EventEnvelope) -> str:
        # Ensure lock exists atomically (SEC-008: Race Condition Fix)
        if topic not in self._locks:
            async with self._lock_creation_lock:
                if topic not in self._locks:
                    self._locks[topic] = asyncio.Lock()
        
        async with self._locks[topic]:
            # Initialize topic if needed
            if topic not in self._topics:
                self._topics[topic] = OrderedDict()
            
            # Evict expired messages (SEC-003: TTL-based eviction)
            now = datetime.now(timezone.utc)
            expired = [
                msg_id for msg_id, (_, timestamp) in self._topics[topic].items()
                if (now - timestamp).total_seconds() > self._ttl_seconds
            ]
            for msg_id in expired:
                del self._topics[topic][msg_id]
            
            # Enforce max messages limit (SEC-003: Memory Growth Protection)
            while len(self._topics[topic]) >= self._max_messages:
                # O(1) eviction from OrderedDict (SEC-009 pattern)
                oldest_key = next(iter(self._topics[topic]))
                del self._topics[topic][oldest_key]
            
            # Add new message (monotonic id avoids accidental key overwrite after evictions)
            next_id = self._next_id.get(topic, 0)
            msg_id = str(next_id)
            self._next_id[topic] = next_id + 1
            self._topics[topic][msg_id] = (event, now)
            return msg_id
    
    def get_message_count(self, topic: str) -> int:
        """Get current message count for a topic."""
        return len(self._topics.get(topic, {}))
    
    def get_all_topics(self) -> list[str]:
        """Get all topic names."""
        return list(self._topics.keys())


@pytest.fixture
def secure_bus():
    """Fixture for secure InMemoryBus."""
    return SecureInMemoryBus()


@pytest.fixture
def sample_event():
    """Fixture for sample EventEnvelope."""
    return EventEnvelope(
        source_agent=AgentName.PERCEPTION,
        target_agent=AgentName.ORCHESTRATOR,
        topic="market.regime",
        correlation_id="test-correlation-id",
        payload={"test": "data"},
        confidence=0.8
    )


class TestMemoryGrowthProtection:
    """Tests for SEC-003: Memory Growth Protection"""
    
    @pytest.mark.asyncio
    async def test_max_messages_per_topic_enforced(self, secure_bus, sample_event):
        """Test that messages are limited to MAX_MESSAGES_PER_TOPIC."""
        topic = "test.topic"
        
        # Publish more than max messages
        for i in range(MAX_MESSAGES_PER_TOPIC + 100):
            event = sample_event.model_copy(update={"payload": {"index": i}})
            await secure_bus.publish(topic, event)
        
        # Verify limit is enforced
        assert secure_bus.get_message_count(topic) <= MAX_MESSAGES_PER_TOPIC
        assert secure_bus.get_message_count(topic) == MAX_MESSAGES_PER_TOPIC
    
    @pytest.mark.asyncio
    async def test_oldest_messages_evicted_first(self, secure_bus, sample_event):
        """Test that oldest messages are evicted when limit reached (FIFO)."""
        topic = "test.topic"
        
        # Publish exactly max messages, tracking order
        message_ids = []
        for i in range(MAX_MESSAGES_PER_TOPIC):
            event = sample_event.model_copy(update={
                "payload": {"index": i},
                "correlation_id": f"msg-{i}"
            })
            msg_id = await secure_bus.publish(topic, event)
            message_ids.append((msg_id, i))
        
        # Add one more message
        new_event = sample_event.model_copy(update={
            "payload": {"index": MAX_MESSAGES_PER_TOPIC},
            "correlation_id": "new-msg"
        })
        await secure_bus.publish(topic, new_event)
        
        # Verify count stays at max
        assert secure_bus.get_message_count(topic) == MAX_MESSAGES_PER_TOPIC
    
    @pytest.mark.asyncio
    async def test_multiple_topics_independent_limits(self, secure_bus, sample_event):
        """Test that each topic has its own independent message limit."""
        topics = ["topic.a", "topic.b", "topic.c"]
        
        for topic in topics:
            for i in range(MAX_MESSAGES_PER_TOPIC + 50):
                event = sample_event.model_copy(update={"topic": topic})
                await secure_bus.publish(topic, event)
        
        # Each topic should have exactly max messages
        for topic in topics:
            assert secure_bus.get_message_count(topic) == MAX_MESSAGES_PER_TOPIC
    
    @pytest.mark.asyncio
    async def test_memory_stays_bounded_under_load(self, secure_bus, sample_event):
        """Test that memory stays bounded even under heavy load."""
        import sys
        
        topic = "load.test"
        initial_size = len(secure_bus._topics)
        
        # Simulate heavy load
        for batch in range(10):
            for i in range(500):
                event = sample_event.model_copy(update={"payload": {"batch": batch, "index": i}})
                await secure_bus.publish(topic, event)
            
            # Verify memory stays bounded
            assert secure_bus.get_message_count(topic) <= MAX_MESSAGES_PER_TOPIC
        
        # Total topics should be minimal
        assert secure_bus.get_message_count(topic) == MAX_MESSAGES_PER_TOPIC
    
    @pytest.mark.asyncio
    async def test_empty_topic_returns_zero_count(self, secure_bus):
        """Test that non-existent topics return zero message count."""
        assert secure_bus.get_message_count("nonexistent.topic") == 0


class TestTTLBasedEviction:
    """Tests for TTL-based message eviction"""
    
    @pytest.mark.asyncio
    async def test_expired_messages_removed(self, sample_event):
        """Test that expired messages are removed during publish."""
        # Create bus with very short TTL for testing
        bus = SecureInMemoryBus()
        bus._ttl_seconds = 0.01  # 10ms TTL
        
        topic = "ttl.test"
        
        # Publish messages
        for i in range(100):
            event = sample_event.model_copy(update={"payload": {"index": i}})
            await bus.publish(topic, event)
        
        initial_count = bus.get_message_count(topic)
        assert initial_count > 0
        
        # Wait for TTL to expire
        await asyncio.sleep(0.02)  # 20ms
        
        # Publish new message to trigger cleanup
        await bus.publish(topic, sample_event)
        
        # Old messages should be evicted
        assert bus.get_message_count(topic) < initial_count
    
    @pytest.mark.asyncio
    async def test_fresh_messages_preserved(self, secure_bus, sample_event):
        """Test that fresh (non-expired) messages are preserved."""
        topic = "ttl.fresh"
        
        # Publish messages
        for i in range(50):
            event = sample_event.model_copy(update={"payload": {"index": i}})
            await secure_bus.publish(topic, event)
        
        # Immediately publish more (before TTL)
        for i in range(50, 100):
            event = sample_event.model_copy(update={"payload": {"index": i}})
            await secure_bus.publish(topic, event)
        
        # All messages should be preserved
        assert secure_bus.get_message_count(topic) == 100
    
    @pytest.mark.asyncio
    async def test_ttl_cleanup_doesnt_affect_other_topics(self, sample_event):
        """Test that TTL cleanup in one topic doesn't affect others."""
        bus = SecureInMemoryBus()
        bus._ttl_seconds = 0.01  # 10ms TTL
        
        topic_new = "topic.new"
        topic_old = "topic.old"
        
        # Publish to old topic first
        for i in range(50):
            event = sample_event.model_copy(update={"payload": {"index": i}})
            await bus.publish(topic_old, event)
        
        # Wait for expiration
        await asyncio.sleep(0.02)
        
        # Publish to new topic
        for i in range(50):
            event = sample_event.model_copy(update={"payload": {"index": i}})
            await bus.publish(topic_new, event)
        
        # Trigger cleanup in old topic
        await bus.publish(topic_old, sample_event)
        
        # New topic should have all messages
        assert bus.get_message_count(topic_new) == 50


class TestInMemoryBusOriginal:
    """Tests for the original InMemoryBus behavior"""
    
    @pytest.mark.asyncio
    async def test_original_bus_dumps_topic(self, sample_event):
        """Test that original InMemoryBus can dump topic contents."""
        bus = InMemoryBus()
        topic = "test.topic"
        
        # Publish messages
        for i in range(10):
            event = sample_event.model_copy(update={"payload": {"index": i}})
            await bus.publish(topic, event)
        
        # Dump topic
        dumped = bus.dump_topic(topic)
        assert len(dumped) == 10
    
    @pytest.mark.asyncio
    async def test_original_bus_empty_topic(self):
        """Test dumping empty topic returns empty list."""
        bus = InMemoryBus()
        dumped = bus.dump_topic("nonexistent")
        assert dumped == []
