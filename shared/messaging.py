from __future__ import annotations

import asyncio
import json
from abc import ABC, abstractmethod
from collections import defaultdict
from typing import Any

import redis.asyncio as redis

from shared.contracts import EventEnvelope
from shared.security import get_secure_logger

# Initialize secure logger
logger = get_secure_logger('messaging')


class MessageBus(ABC):
    @abstractmethod
    async def publish(self, topic: str, event: EventEnvelope) -> str:
        raise NotImplementedError


class RedisStreamsBus(MessageBus):
    def __init__(self, redis_url: str) -> None:
        # Log connection attempt without exposing credentials
        logger.info("Initializing RedisStreamsBus connection")
        
        self._client = redis.from_url(redis_url, decode_responses=True)
        self._redis_url = redis_url  # Store for reconnection if needed

    async def publish(self, topic: str, event: EventEnvelope) -> str:
        try:
            result = await self._client.xadd(topic, {"event": event.model_dump_json()})
            logger.debug(f"Published event to topic: {topic}")
            return result
        except Exception as e:
            # Log error without exposing connection details
            logger.error(f"Failed to publish to topic {topic}: {type(e).__name__}")
            raise

    async def read(
        self,
        topic: str,
        last_id: str = "$",
        count: int = 10,
        block_ms: int = 1000
    ) -> list[dict[str, Any]]:
        try:
            rows = await self._client.xread(
                {topic: last_id},
                count=count,
                block=block_ms
            )
            output: list[dict[str, Any]] = []
            for _, messages in rows:
                for entry_id, fields in messages:
                    payload = fields.get("event")
                    if payload:
                        output.append({"id": entry_id, "event": json.loads(payload)})
            
            logger.debug(f"Read {len(output)} messages from topic: {topic}")
            return output
        except Exception as e:
            logger.error(f"Failed to read from topic {topic}: {type(e).__name__}")
            raise


class InMemoryBus(MessageBus):
    def __init__(self) -> None:
        self._topics: dict[str, list[EventEnvelope]] = defaultdict(list)
        self._locks: dict[str, asyncio.Lock] = {}
        self._lock_creation_lock = asyncio.Lock()
        logger.info("Initialized InMemoryBus")

    def get_lock_count(self) -> int:
        """Expose lock count for diagnostics/tests."""
        return len(self._locks)

    async def publish(self, topic: str, event: EventEnvelope) -> str:
        # Ensure lock exists atomically
        if topic not in self._locks:
            async with self._lock_creation_lock:
                if topic not in self._locks:
                    self._locks[topic] = asyncio.Lock()
        
        async with self._locks[topic]:
            self._topics[topic].append(event)
            index = str(len(self._topics[topic]) - 1)
            logger.debug(f"Published event to in-memory topic: {topic} (index: {index})")
            return index

    def dump_topic(self, topic: str) -> list[EventEnvelope]:
        messages = list(self._topics.get(topic, []))
        logger.debug(f"Dumped {len(messages)} messages from in-memory topic: {topic}")
        return messages
