from __future__ import annotations

from typing import Protocol

from shared.contracts import (
    LLMGenerateRequest,
    LLMGenerateResponse,
    MemoryRecordInput,
    MemoryResult,
    MemorySearchInput,
    SandboxExecutionInput,
    SandboxExecutionOutput,
)


class LLMClient(Protocol):
    async def generate(self, request: LLMGenerateRequest) -> LLMGenerateResponse:
        raise NotImplementedError


class SandboxRunner(Protocol):
    async def execute(self, request: SandboxExecutionInput) -> SandboxExecutionOutput:
        raise NotImplementedError


class MemoryStore(Protocol):
    async def add(self, record: MemoryRecordInput) -> MemoryResult:
        raise NotImplementedError

    async def search(self, query: MemorySearchInput) -> list[MemoryResult]:
        raise NotImplementedError

    async def update(self, memory_id: str, record: MemoryRecordInput) -> MemoryResult:
        raise NotImplementedError

    async def delete(self, memory_id: str) -> bool:
        raise NotImplementedError


class MarketDataProvider(Protocol):
    async def snapshot(self, symbols: list[str], expiry: str | None = None) -> list[dict]:
        raise NotImplementedError
