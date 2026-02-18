from __future__ import annotations

import uuid
from typing import Any

import httpx

from shared.adapters.base import MemoryStore
from shared.contracts import MemoryMetadata, MemoryRecordInput, MemoryResult, MemorySearchInput
from shared.errors import ProviderError, ProviderTimeoutError


class Mem0Store(MemoryStore):
    def __init__(
        self,
        api_key: str,
        base_url: str,
        timeout_seconds: int = 20,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._client = client or httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=True)

    async def add(self, record: MemoryRecordInput) -> MemoryResult:
        scope = _scope_filters_from_namespace(record.namespace)
        metadata = {**record.metadata.model_dump(), "namespace": record.namespace}
        payload = {
            # Mem0 platform API uses messages-based memory ingestion.
            "messages": [{"role": "user", "content": record.content}],
            "memory": record.content,
            "metadata": metadata,
            "version": "v2",
            **scope,
        }
        data = await self._request("POST", "/memories/", payload)
        memory_id = _extract_memory_id(data)
        if not memory_id:
            memory_id = str(uuid.uuid4())
        return MemoryResult(
            memory_id=memory_id,
            namespace=record.namespace,
            content=record.content,
            metadata=record.metadata,
        )

    async def search(self, query: MemorySearchInput) -> list[MemoryResult]:
        scope = _scope_filters_from_namespace(query.namespace)
        payload = {
            "query": query.query,
            "limit": query.limit,
            "version": "v2",
            **scope,
        }
        data = await self._request("POST", "/memories/search/", payload)
        items = _extract_items(data)
        ns_prefix = query.namespace.replace("*", "")

        output: list[MemoryResult] = []
        for row in items:
            metadata_raw = row.get("metadata") if isinstance(row, dict) else None
            if not isinstance(metadata_raw, dict):
                metadata_raw = {}

            namespace = (
                row.get("namespace")
                if isinstance(row, dict)
                else None
            ) or metadata_raw.get("namespace") or query.namespace
            if ns_prefix and not str(namespace).startswith(ns_prefix):
                continue

            agent = str(metadata_raw.get("agent") or scope.get("agent_id") or "unknown")
            confidence = _to_float(metadata_raw.get("confidence"), 0.5)
            ttl = int(_to_float(metadata_raw.get("ttl"), 86_400))
            metadata = MemoryMetadata(
                agent=agent,
                symbol=metadata_raw.get("symbol"),
                strategy=metadata_raw.get("strategy"),
                timeframe=metadata_raw.get("timeframe"),
                confidence=confidence,
                ttl=max(ttl, 1),
            )
            output.append(
                MemoryResult(
                    memory_id=str(
                        row.get("id")
                        if isinstance(row, dict)
                        else ""
                    )
                    or str(
                        row.get("memory_id")
                        if isinstance(row, dict)
                        else ""
                    )
                    or str(uuid.uuid4()),
                    namespace=str(namespace),
                    content=(
                        row.get("content")
                        if isinstance(row, dict)
                        else None
                    )
                    or (
                        row.get("memory")
                        if isinstance(row, dict)
                        else None
                    )
                    or (
                        row.get("text")
                        if isinstance(row, dict)
                        else None
                    )
                    or "",
                    score=_to_float(row.get("score"), None) if isinstance(row, dict) else None,
                    metadata=metadata,
                )
            )
        return output[: query.limit]

    async def update(self, memory_id: str, record: MemoryRecordInput) -> MemoryResult:
        metadata = {**record.metadata.model_dump(), "namespace": record.namespace}
        payload = {
            "memory": record.content,
            "metadata": metadata,
            "agent_id": record.metadata.agent,
        }
        await self._request("PUT", f"/memories/{memory_id}/", payload)
        return MemoryResult(
            memory_id=memory_id,
            namespace=record.namespace,
            content=record.content,
            metadata=record.metadata,
        )

    async def delete(self, memory_id: str) -> bool:
        await self._request("DELETE", f"/memories/{memory_id}/", None)
        return True

    async def _request(self, method: str, path: str, payload: dict | None) -> Any:
        headers = {
            "Authorization": f"Token {self._api_key}",
            "Content-Type": "application/json",
        }
        try:
            resp = await self._client.request(
                method,
                f"{self._base_url}{path}",
                json=payload,
                headers=headers,
                follow_redirects=True,
            )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Mem0 request timed out") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Mem0 request failed: {exc}") from exc

        if resp.status_code >= 400:
            raise ProviderError(f"Mem0 HTTP {resp.status_code}: {resp.text}")

        if not resp.content:
            return {}

        try:
            return resp.json()
        except ValueError:
            return {"raw": resp.text}


def _scope_filters_from_namespace(namespace: str) -> dict[str, str]:
    parts = namespace.split("/")
    if len(parts) >= 2 and parts[0] == "mem":
        scope = parts[1]
        if scope == "shared":
            return {"user_id": "shared"}
        if scope and scope != "*":
            return {"agent_id": scope}
    return {"app_id": "financial-agents"}


def _extract_items(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in ("results", "memories", "data"):
            value = data.get(key)
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]
        if "id" in data or "memory_id" in data:
            return [data]
    return []


def _extract_memory_id(data: Any) -> str:
    items = _extract_items(data)
    for row in items:
        for key in ("id", "memory_id", "event_id"):
            value = row.get(key)
            if value:
                return str(value)
    if isinstance(data, dict):
        for key in ("id", "memory_id", "event_id"):
            value = data.get(key)
            if value:
                return str(value)
    return ""


def _to_float(value: Any, default: float | None = 0.0) -> float | None:
    try:
        if value is None:
            return default
        return float(value)
    except Exception:
        return default
