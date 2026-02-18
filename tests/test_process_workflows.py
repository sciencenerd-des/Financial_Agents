from __future__ import annotations

import pytest

from shared.adapters.in_memory import InMemoryMemoryStore
from shared.contracts import LLMGenerateRequest, LLMGenerateResponse, MemorySearchInput
from workflows.process_workflows import ProcessWorkflowRunner


class StaticLLM:
    def __init__(self, responses: list[dict]) -> None:
        self._responses = responses
        self.calls: list[LLMGenerateRequest] = []

    async def generate(self, request: LLMGenerateRequest) -> LLMGenerateResponse:
        self.calls.append(request)
        idx = min(len(self.calls) - 1, len(self._responses) - 1)
        return LLMGenerateResponse(content=self._responses[idx], raw={"mock": True})


@pytest.mark.asyncio
async def test_journal_workflow_ok_and_persisted() -> None:
    llm = StaticLLM(
        [
            {
                "result": {
                    "status": "OK",
                    "trade": {
                        "market": "NIFTY",
                        "contract": {"expiry": "2026-02-19", "strike": 22500, "type": "CE"},
                        "entry_time": "09:30",
                        "exit_time": "09:42",
                        "entry_price": 104.5,
                        "exit_price": 121.0,
                        "bid": 104.2,
                        "ask": 104.8,
                        "spread_pct": 0.57,
                        "planned_invalidation": 98.0,
                        "planned_targets": [118.0, 125.0],
                        "result": {"pnl": 825.0, "r_multiple": 1.8},
                    },
                    "tags": {
                        "setup": "BALANCE_BREAKOUT",
                        "entry_quality": "OK",
                        "risk_quality": "GOOD",
                        "exit_quality": "DISCIPLINED",
                    },
                    "rule_breaks": [],
                    "what_happened": "Breakout held above ORH and moved to first target.",
                    "one_fix_next_time": "Size down by one lot when spread exceeds 0.50%.",
                    "missing_fields": [],
                },
                "human_brief": "Clean breakout execution with controlled risk.",
            }
        ]
    )

    memory = InMemoryMemoryStore()
    runner = ProcessWorkflowRunner(llm, memory)

    result = await runner.run_journal_automation("sample trade text")

    assert result["workflow"] == "journal_automation"
    assert result["json"]["status"] == "OK"

    saved = await memory.search(MemorySearchInput(namespace="mem/translation/*", query="journal_automation", limit=5))
    assert saved


@pytest.mark.asyncio
async def test_live_referee_repair_path_works() -> None:
    llm = StaticLLM(
        [
            {"bad": "payload"},
            {
                "result": {
                    "status": "OK",
                    "timestamp": "09:31",
                    "action": "WATCH",
                    "setup": "REJECTION",
                    "direction_bias": "LONG_BIAS",
                    "key_level_in_play": {"name": "VWAP", "price": 22511.5},
                    "candidate_contract": {
                        "expiry": "2026-02-19",
                        "strike": 22500,
                        "type": "CE",
                        "spread_pct": 0.22,
                        "volume": 125000,
                        "oi": 42000,
                    },
                    "entry_plan": {
                        "trigger_definition": "Wait for candle close above VWAP and ORH.",
                        "entry_type": "CANDLE_CLOSE_CONFIRMATION",
                    },
                    "risk_plan": {
                        "invalidation_level": 22492.0,
                        "targets": [22540.0, 22562.0],
                        "exit_fast_signal": "Exit if close back below VWAP.",
                    },
                    "checklist": {
                        "risk_ok": True,
                        "time_ok": True,
                        "spread_ok": True,
                        "trigger_ok": True,
                        "stop_defined": True,
                    },
                    "reasons": ["spread_pct=0.22 <= 0.30"],
                    "missing_fields": [],
                },
                "human_brief": "Setup is not confirmed yet. Watch for close above VWAP/ORH.",
            },
        ]
    )

    runner = ProcessWorkflowRunner(llm, InMemoryMemoryStore())
    result = await runner.run_live_referee("sample live snapshot", local_time="09:31 IST")

    assert result["json"]["action"] == "WATCH"
    assert len(llm.calls) == 2


@pytest.mark.asyncio
async def test_weekly_review_invalid_returns_insufficient_data() -> None:
    llm = StaticLLM([{"x": 1}, {"y": 2}])
    runner = ProcessWorkflowRunner(llm, InMemoryMemoryStore())

    result = await runner.run_weekly_review("bad weekly table")

    assert result["json"]["status"] == "INSUFFICIENT_DATA"
    assert "response_schema_validation_failed" in result["json"]["missing_fields"]
