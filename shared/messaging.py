from __future__ import annotations

import asyncio
import json
from abc import ABC, abstractmethod
from collections import defaultdict
from typing import Any

import redis.asyncio as redis

from shared.contracts import EventEnvelope


class MessageBus(ABC):
    @abstractmethod
    async def publish(self, topic: str, event: EventEnvelope) -> str:
        raise NotImplementedError


class RedisStreamsBus(MessageBus):
    def __init__(self, redis_url: str) -> None:
        self._client = redis.from_url(redis_url, decode_responses=True)

    async def publish(self, topic: str, event: EventEnvelope) -> str:
        return await self._client.xadd(topic, {"event": event.model_dump_json()})

    async def read(self, topic: str, last_id: str = "$", count: int = 10, block_ms: int = 1000) -> list[dict[str, Any]]:
        rows = await self._client.xread({topic: last_id}, count=count, block=block_ms)
        output: list[dict[str, Any]] = []
        for _, messages in rows:
            for entry_id, fields in messages:
                payload = fields.get("event")
                if payload:
                    output.append({"id": entry_id, "event": json.loads(payload)})
        return output


class InMemoryBus(MessageBus):
    def __init__(self) -> None:
        self._topics: dict[str, list[EventEnvelope]] = defaultdict(list)
        self._locks: dict[str, asyncio.Lock] = {}
        self._lock_creation_lock = asyncio.Lock()

    async def publish(self, topic: str, event: EventEnvelope) -> str:
        # Ensure lock exists atomically
        if topic not in self._locks:
            async with self._lock_creation_lock:
                if topic not in self._locks:
                    self._locks[topic] = asyncio.Lock()
        
        async with self._locks[topic]:
            self._topics[topic].append(event)
            return str(len(self._topics[topic]) - 1)

    def dump_topic(self, topic: str) -> list[EventEnvelope]:
        return list(self._topics.get(topic, []))
