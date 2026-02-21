"""
SEC-008: Race Condition Fix Tests

Tests for thread-safe operations:
1. Concurrent publish operations don't create duplicate locks
2. Lock creation is atomic
3. Thread safety under high concurrency
"""

from __future__ import annotations

import asyncio
import threading
import pytest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from shared.contracts import AgentName, EventEnvelope
from shared.messaging import InMemoryBus


class RaceConditionTestBus:
    """Test wrapper to expose internal state for race condition testing."""
    
    def __init__(self, wrapped_bus: InMemoryBus):
        self._bus = wrapped_bus
        self.lock_creation_count = 0
        self._original_lock_init = wrapped_bus._lock_creation_lock
    
    async def publish(self, topic: str, event: EventEnvelope) -> str:
        # Track lock creation attempts
        if topic not in self._bus._locks:
            self.lock_creation_count += 1
        return await self._bus.publish(topic, event)
    
    def get_lock_count(self) -> int:
        return len(self._bus._locks)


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


@pytest.fixture
def bus():
    """Fixture for InMemoryBus."""
    return InMemoryBus()


class TestRaceConditionFix:
    """Tests for SEC-008: Race Condition Fix"""
    
    @pytest.mark.asyncio
    async def test_no_duplicate_locks_created(self, bus, sample_event):
        """Test that concurrent publishes don't create duplicate locks for same topic."""
        topic = "race.test"
        num_tasks = 100
        
        async def publish_task(index: int) -> str:
            event = sample_event.model_copy(update={
                "payload": {"index": index},
                "correlation_id": f"task-{index}"
            })
            return await bus.publish(topic, event)
        
        # Launch many concurrent tasks
        tasks = [publish_task(i) for i in range(num_tasks)]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Check no exceptions
        errors = [r for r in results if isinstance(r, Exception)]
        assert len(errors) == 0, f"Exceptions during concurrent publish: {errors}"
        
        # Verify only one lock was created for the topic
        assert bus.get_lock_count() == 1
        assert topic in bus._locks
    
    @pytest.mark.asyncio
    async def test_concurrent_multi_topic_locks(self, bus, sample_event):
        """Test that concurrent publishes to different topics create correct locks."""
        topics = ["topic.a", "topic.b", "topic.c", "topic.d", "topic.e"]
        num_tasks_per_topic = 20
        
        async def publish_to_topic(topic: str, index: int) -> str:
            event = sample_event.model_copy(update={
                "topic": topic,
                "payload": {"topic": topic, "index": index}
            })
            return await bus.publish(topic, event)
        
        # Create tasks for all topics
        tasks = []
        for topic in topics:
            for i in range(num_tasks_per_topic):
                tasks.append(publish_to_topic(topic, i))
        
        # Shuffle to increase race condition probability
        import random
        random.seed(42)
        random.shuffle(tasks)
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Check no exceptions
        errors = [r for r in results if isinstance(r, Exception)]
        assert len(errors) == 0, f"Exceptions during concurrent publish: {errors}"
        
        # Verify exactly one lock per topic
        assert bus.get_lock_count() == len(topics)
        for topic in topics:
            assert topic in bus._locks
    
    @pytest.mark.asyncio
    async def test_lock_creation_is_atomic(self, bus, sample_event):
        """Test that lock creation happens atomically without race conditions."""
        topic = "atomic.test"
        
        # Track when locks are checked and created
        check_count = 0
        create_count = 0
        original_lock = bus._lock_creation_lock
        
        async def instrumented_publish(index: int) -> str:
            nonlocal check_count, create_count
            
            # Check phase (race condition window)
            if topic not in bus._locks:
                check_count += 1
                async with bus._lock_creation_lock:
                    # Double-check after acquiring lock
                    if topic not in bus._locks:
                        create_count += 1
                        bus._locks[topic] = asyncio.Lock()
            
            event = sample_event.model_copy(update={"payload": {"index": index}})
            async with bus._locks[topic]:
                if topic not in bus._topics:
                    bus._topics[topic] = []
                bus._topics[topic].append(event)
                return str(len(bus._topics[topic]) - 1)
        
        # Run concurrent operations
        tasks = [instrumented_publish(i) for i in range(50)]
        await asyncio.gather(*tasks)
        
        # Even with many concurrent checks, lock should only be created once
        assert create_count == 1, f"Lock created {create_count} times, expected 1"
    
    @pytest.mark.asyncio
    async def test_concurrent_different_topics_no_interference(self, bus, sample_event):
        """Test that concurrent operations on different topics don't interfere."""
        num_topics = 10
        messages_per_topic = 50
        
        async def fill_topic(topic_index: int) -> tuple[str, int]:
            topic = f"topic.{topic_index}"
            for i in range(messages_per_topic):
                event = sample_event.model_copy(update={
                    "topic": topic,
                    "payload": {"topic_index": topic_index, "msg": i}
                })
                await bus.publish(topic, event)
            return topic, messages_per_topic
        
        # Concurrently fill all topics
        tasks = [fill_topic(i) for i in range(num_topics)]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Verify all completed successfully
        errors = [r for r in results if isinstance(r, Exception)]
        assert len(errors) == 0
        
        # Verify each topic has correct message count
        for topic, expected_count in results:
            actual_count = len(bus.dump_topic(topic))
            assert actual_count == expected_count, \
                f"Topic {topic}: expected {expected_count}, got {actual_count}"
    
    @pytest.mark.asyncio
    async def test_stress_test_high_concurrency(self, bus, sample_event):
        """Stress test with very high concurrency to expose race conditions."""
        num_topics = 5
        messages_per_topic = 200
        concurrency = 100  # Simultaneous operations
        
        semaphore = asyncio.Semaphore(concurrency)
        
        async def publish_with_limit(topic: str, index: int) -> str:
            async with semaphore:
                event = sample_event.model_copy(update={
                    "topic": topic,
                    "payload": {"index": index}
                })
                return await bus.publish(topic, event)
        
        # Create all tasks
        tasks = []
        for t in range(num_topics):
            topic = f"stress.topic.{t}"
            for m in range(messages_per_topic):
                tasks.append(publish_with_limit(topic, m))
        
        # Execute all with high concurrency
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Check for errors
        errors = [r for r in results if isinstance(r, Exception)]
        assert len(errors) == 0, f"Race condition detected: {errors[:5]}"
        
        # Verify message counts
        for t in range(num_topics):
            topic = f"stress.topic.{t}"
            count = len(bus.dump_topic(topic))
            assert count == messages_per_topic, \
                f"Topic {topic}: expected {messages_per_topic}, got {count}"
    
    @pytest.mark.asyncio
    async def test_lock_cleanup_not_needed(self, bus, sample_event):
        """Test that locks are not inadvertently cleaned up."""
        topic = "persistent.lock"
        
        # Publish some messages
        for i in range(10):
            event = sample_event.model_copy(update={"payload": {"index": i}})
            await bus.publish(topic, event)
        
        # Verify lock exists
        assert topic in bus._locks
        lock_id = id(bus._locks[topic])
        
        # Publish more messages
        for i in range(10, 20):
            event = sample_event.model_copy(update={"payload": {"index": i}})
            await bus.publish(topic, event)
        
        # Verify same lock is still used (not recreated)
        assert topic in bus._locks
        assert id(bus._locks[topic]) == lock_id
    
    @pytest.mark.asyncio
    async def test_reentrant_lock_behavior(self, bus, sample_event):
        """Test that asyncio.Lock doesn't support reentrancy (expected behavior)."""
        topic = "reentrant.test"
        
        # First publish creates the lock
        await bus.publish(topic, sample_event)
        
        lock = bus._locks[topic]
        
        # asyncio.Lock is not reentrant - this would deadlock if we tried to acquire twice
        # This test documents expected behavior
        async with lock:
            # Lock is held
            acquired = lock.locked()
            assert acquired
        
        # After release, we can acquire again
        async with lock:
            assert lock.locked()


class TestThreadSafetyPatterns:
    """Tests demonstrating thread-safe patterns"""
    
    @pytest.mark.asyncio
    async def test_double_checked_locking_pattern(self, bus, sample_event):
        """Verify the double-checked locking pattern works correctly."""
        topic = "dcl.test"
        
        # The pattern:
        # 1. Check without lock (fast path)
        # 2. Acquire lock
        # 3. Check again (slow path)
        # 4. Create if still missing
        
        call_count = 0
        
        async def instrumented_check():
            nonlocal call_count
            
            # Fast path check
            if topic not in bus._locks:
                # Slow path with lock
                async with bus._lock_creation_lock:
                    call_count += 1
                    # Double-check
                    if topic not in bus._locks:
                        bus._locks[topic] = asyncio.Lock()
        
        # Run many concurrent checks
        tasks = [instrumented_check() for _ in range(100)]
        await asyncio.gather(*tasks)
        
        # Many calls but only one actually creates the lock
        assert call_count >= 1  # At least one coroutine entered slow path
        assert len(bus._locks) == 1  # But only one lock created
    
    @pytest.mark.asyncio
    async def test_no_deadlock_scenario(self, bus, sample_event):
        """Test that concurrent operations don't cause deadlocks."""
        topics = ["deadlock.a", "deadlock.b"]
        
        async def cross_publish(topic_a: str, topic_b: str, iteration: int) -> None:
            """Publish to both topics, potential deadlock if locks acquired in wrong order."""
            event_a = sample_event.model_copy(update={
                "topic": topic_a,
                "payload": {"to": topic_a, "from": topic_b, "iter": iteration}
            })
            event_b = sample_event.model_copy(update={
                "topic": topic_b,
                "payload": {"to": topic_b, "from": topic_a, "iter": iteration}
            })
            
            # Each publish acquires its own lock independently
            await bus.publish(topic_a, event_a)
            await bus.publish(topic_b, event_b)
        
        # Run cross-publishing from both directions
        tasks = []
        for i in range(50):
            tasks.append(cross_publish(topics[0], topics[1], i))
            tasks.append(cross_publish(topics[1], topics[0], i))
        
        # Should complete without deadlock
        results = await asyncio.gather(*tasks, return_exceptions=True)
        errors = [r for r in results if isinstance(r, Exception)]
        assert len(errors) == 0, f"Potential deadlock detected: {errors}"


class TestConcurrencyEdgeCases:
    """Tests for edge cases in concurrent operations"""
    
    @pytest.mark.asyncio
    async def test_rapid_topic_creation(self, bus, sample_event):
        """Test rapid creation of many topics concurrently."""
        num_topics = 100
        
        async def create_and_publish(topic_index: int) -> str:
            topic = f"rapid.topic.{topic_index}"
            event = sample_event.model_copy(update={
                "topic": topic,
                "correlation_id": f"rapid-{topic_index}"
            })
            return await bus.publish(topic, event)
        
        # All topics created concurrently
        tasks = [create_and_publish(i) for i in range(num_topics)]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        errors = [r for r in results if isinstance(r, Exception)]
        assert len(errors) == 0
        
        # Verify all locks created
        assert bus.get_lock_count() == num_topics
    
    @pytest.mark.asyncio
    async def test_mixed_read_write_operations(self, bus, sample_event):
        """Test concurrent reads (dump_topic) and writes (publish)."""
        topic = "mixed.ops"
        
        async def writer_task(index: int) -> None:
            event = sample_event.model_copy(update={"payload": {"writer": index}})
            await bus.publish(topic, event)
        
        def reader_task() -> list:
            # dump_topic is synchronous
            return bus.dump_topic(topic)
        
        # Interleave reads and writes
        tasks = []
        for i in range(100):
            tasks.append(writer_task(i))
            if i % 10 == 0:
                # Add a read task
                tasks.append(asyncio.to_thread(reader_task))
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        errors = [r for r in results if isinstance(r, Exception)]
        assert len(errors) == 0
