from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass
from typing import Any

from shared.contracts import (
    LLMGenerateRequest,
    LLMGenerateResponse,
    MemoryRecordInput,
    MemoryResult,
    MemorySearchInput,
    SandboxExecutionInput,
    SandboxExecutionOutput,
    SandboxExecutionStatus,
)


class MockLLMClient:
    async def generate(self, request: LLMGenerateRequest) -> LLMGenerateResponse:
        joined = "\n".join(m.content for m in request.messages)
        seed = int(hashlib.md5(joined.encode("utf-8")).hexdigest()[:8], 16)
        confidence = ((seed % 40) + 60) / 100
        content = {
            "strategy": "defined_risk_vertical",
            "entry_conditions": ["regime confirms bias", "spread <= threshold"],
            "exit_conditions": ["target reached", "risk limit breached", "time stop"],
            "rationale": "Mock GLM response used because ZAI key is missing.",
            "confidence": round(confidence, 2),
        }
        return LLMGenerateResponse(content=content, raw={"mock": True, "seed": seed})


class InMemoryMemoryStore:
    def __init__(self) -> None:
        self._records: dict[str, MemoryResult] = {}

    async def add(self, record: MemoryRecordInput) -> MemoryResult:
        memory_id = str(uuid.uuid4())
        result = MemoryResult(
            memory_id=memory_id,
            namespace=record.namespace,
            content=record.content,
            metadata=record.metadata,
            score=None,
        )
        self._records[memory_id] = result
        return result

    async def search(self, query: MemorySearchInput) -> list[MemoryResult]:
        q = query.query.lower()
        matches: list[MemoryResult] = []
        for rec in self._records.values():
            if not rec.namespace.startswith(query.namespace.replace("*", "")):
                continue
            score = 1.0 if q and q in rec.content.lower() else 0.4
            matches.append(
                MemoryResult(
                    memory_id=rec.memory_id,
                    namespace=rec.namespace,
                    content=rec.content,
                    metadata=rec.metadata,
                    score=score,
                )
            )
        matches.sort(key=lambda x: x.score or 0, reverse=True)
        return matches[: query.limit]

    async def update(self, memory_id: str, record: MemoryRecordInput) -> MemoryResult:
        updated = MemoryResult(
            memory_id=memory_id,
            namespace=record.namespace,
            content=record.content,
            metadata=record.metadata,
            score=None,
        )
        self._records[memory_id] = updated
        return updated

    async def delete(self, memory_id: str) -> bool:
        return self._records.pop(memory_id, None) is not None


class MockSandboxRunner:
    async def execute(self, request: SandboxExecutionInput) -> SandboxExecutionOutput:
        started = time.time()
        stdout = f"Executed {request.language} task={request.task_id}"
        return SandboxExecutionOutput(
            status=SandboxExecutionStatus.SUCCESS,
            stdout=stdout,
            stderr="",
            artifacts=request.artifacts_expected,
            exit_code=0,
            runtime_ms=int((time.time() - started) * 1000),
        )


class MockMarketDataProvider:
    async def snapshot(self, symbols: list[str], expiry: str | None = None) -> list[dict[str, Any]]:
        now = int(time.time())
        output = []
        for idx, symbol in enumerate(symbols):
            output.append(
                {
                    "symbol": symbol,
                    "timestamp": now,
                    "quote": {"ltp": 22000 + idx * 10, "change_pct": 0.3 - idx * 0.05},
                    "option_chain": {
                        "expiry": expiry,
                        "pcr": 0.95 + idx * 0.02,
                        "iv_percentile": 0.55 + idx * 0.03,
                    },
                }
            )
        return output
