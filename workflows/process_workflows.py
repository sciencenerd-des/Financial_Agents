from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from shared.adapters.base import LLMClient, MemoryStore
from shared.contracts import LLMGenerateRequest, LLMMessage, MemoryMetadata, MemoryRecordInput
from shared.time_windows import get_referee_time_context, get_time_window, should_override_check


_GLOBAL_RULES = """
You are an intraday options scalping PROCESS assistant.
Paper trading only. Do not predict markets and do not promise profits.

Grounding rules:
1) Use only the data provided by the user in this request.
2) No external browsing, no unstated news, no assumptions.
3) Every decision must cite exact input values in reasons.
4) No hype and no urgency language.

Output rules:
- Return strictly valid JSON only.
- Top-level keys must be exactly: result, human_brief.
- If data is missing, set result.status=INSUFFICIENT_DATA and fill result.missing_fields.
""".strip()


class JournalContract(BaseModel):
    model_config = ConfigDict(extra="ignore")

    expiry: str
    strike: float
    type: str


class JournalResultMetrics(BaseModel):
    model_config = ConfigDict(extra="ignore")

    pnl: float | None = None
    r_multiple: float | None = None


class JournalTrade(BaseModel):
    model_config = ConfigDict(extra="ignore")

    market: str
    contract: JournalContract
    entry_time: str
    exit_time: str
    entry_price: float
    exit_price: float
    bid: float | None = None
    ask: float | None = None
    spread_pct: float | None = None
    planned_invalidation: float | None = None
    planned_targets: list[float | None] = Field(default_factory=list)
    result: JournalResultMetrics


class JournalTags(BaseModel):
    model_config = ConfigDict(extra="ignore")

    setup: str
    entry_quality: str
    risk_quality: str
    exit_quality: str


class RuleBreak(BaseModel):
    model_config = ConfigDict(extra="ignore")

    rule: str
    evidence: str


class JournalWorkflowResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    status: Literal["OK", "INSUFFICIENT_DATA"]
    trade: JournalTrade
    tags: JournalTags
    rule_breaks: list[RuleBreak] = Field(default_factory=list)
    what_happened: str
    one_fix_next_time: str
    missing_fields: list[str] = Field(default_factory=list)


class LiveRefKeyLevel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    price: float | None = None


class LiveRefContract(BaseModel):
    model_config = ConfigDict(extra="ignore")

    expiry: str
    strike: float
    type: str
    spread_pct: float | None = None
    volume: float | None = None
    oi: float | None = None


class LiveRefEntryPlan(BaseModel):
    model_config = ConfigDict(extra="ignore")

    trigger_definition: str
    entry_type: str


class LiveRefRiskPlan(BaseModel):
    model_config = ConfigDict(extra="ignore")

    invalidation_level: float | None = None
    targets: list[float | None] = Field(default_factory=list)
    exit_fast_signal: str


class LiveRefChecklist(BaseModel):
    model_config = ConfigDict(extra="ignore")

    risk_ok: bool
    time_ok: bool
    spread_ok: bool
    trigger_ok: bool
    stop_defined: bool


class LiveRefWorkflowResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    status: Literal["OK", "INSUFFICIENT_DATA"]
    timestamp: str
    action: Literal["NO_TRADE", "WATCH", "CONSIDER"]
    setup: str
    direction_bias: str
    key_level_in_play: LiveRefKeyLevel
    candidate_contract: LiveRefContract
    entry_plan: LiveRefEntryPlan
    risk_plan: LiveRefRiskPlan
    checklist: LiveRefChecklist
    reasons: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)


class WeeklySummaryStats(BaseModel):
    model_config = ConfigDict(extra="ignore")

    num_trades: int
    win_rate: float | None = None
    avg_r: float | None = None
    expectancy_r: float | None = None
    rule_adherence_rate: float | None = None


class WeeklyBestBucketDefinition(BaseModel):
    model_config = ConfigDict(extra="ignore")

    setup: str
    time_bucket: str
    regime: str


class WeeklyBestBucketStats(BaseModel):
    model_config = ConfigDict(extra="ignore")

    num_trades: int
    avg_r: float | None = None
    win_rate: float | None = None


class WeeklyBestBucket(BaseModel):
    model_config = ConfigDict(extra="ignore")

    definition: WeeklyBestBucketDefinition
    stats: WeeklyBestBucketStats
    why_it_works: list[str] = Field(default_factory=list)


class WeeklyWorstLeak(BaseModel):
    model_config = ConfigDict(extra="ignore")

    leak: str
    frequency: int
    impact: str
    examples: list[str] = Field(default_factory=list)


class WeeklyConstraint(BaseModel):
    model_config = ConfigDict(extra="ignore")

    constraint: str
    why: str
    how_to_measure: str
    success_threshold: str


class WeeklyWorkflowResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    status: Literal["OK", "INSUFFICIENT_DATA"]
    summary_stats: WeeklySummaryStats
    best_bucket: WeeklyBestBucket
    worst_leak: WeeklyWorstLeak
    next_week_constraints: list[WeeklyConstraint] = Field(default_factory=list)
    action_plan: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)


class JournalEnvelope(BaseModel):
    model_config = ConfigDict(extra="ignore")

    result: JournalWorkflowResult
    human_brief: str


class LiveRefEnvelope(BaseModel):
    model_config = ConfigDict(extra="ignore")

    result: LiveRefWorkflowResult
    human_brief: str


class WeeklyEnvelope(BaseModel):
    model_config = ConfigDict(extra="ignore")

    result: WeeklyWorkflowResult
    human_brief: str


@dataclass(frozen=True)
class WorkflowSpec:
    workflow_id: str
    task_prompt: str
    result_model: type[BaseModel]
    envelope_model: type[BaseModel]
    response_schema: dict[str, Any]


class ProcessWorkflowRunner:
    def __init__(self, llm: LLMClient, memory_store: MemoryStore) -> None:
        self._llm = llm
        self._memory_store = memory_store

    async def run_journal_automation(self, trade_details: str) -> dict[str, Any]:
        spec = _build_specs()["journal_automation"]
        return await self._run(spec, trade_details)

    async def run_live_referee(self, live_snapshot: str, local_time: str | None = None) -> dict[str, Any]:
        spec = _build_specs()["live_referee"]
        
        # Inject time window context
        time_ctx = get_referee_time_context()
        time_context_block = (
            f"\n[TIME WINDOW CONTEXT - AUTHORITATIVE]\n"
            f"timestamp_ist: {time_ctx['timestamp_ist']}\n"
            f"market_phase: {time_ctx['market_phase']}\n"
            f"time_ok: {time_ctx['time_ok']}\n"
            f"is_prime_window: {time_ctx['is_prime_window']}\n"
            f"is_avoid_window: {time_ctx['is_avoid_window']}\n"
            f"recommended_check_interval_s: {time_ctx['recommended_check_interval_s']}\n"
            f"RULE: If is_avoid_window=true, checklist.time_ok MUST be false regardless of user input.\n"
        )
        
        extra = f"\nUser local time hint: {local_time}" if local_time else ""
        return await self._run(spec, f"{live_snapshot}{time_context_block}{extra}")

    async def run_weekly_review(self, trades_table: str) -> dict[str, Any]:
        spec = _build_specs()["weekly_review"]
        return await self._run(spec, trades_table)

    async def _run(self, spec: WorkflowSpec, raw_input: str) -> dict[str, Any]:
        prompt = (
            f"{spec.task_prompt}\n\n"
            "User input:\n"
            f"{raw_input.strip()}\n"
        )

        llm_error: str | None = None
        try:
            response = await self._llm.generate(
                LLMGenerateRequest(
                    messages=[
                        LLMMessage(role="system", content=_GLOBAL_RULES),
                        LLMMessage(role="user", content=prompt),
                    ],
                    response_schema=spec.response_schema,
                    temperature=0.0,
                    max_tokens=800,  # FIX (BUG-03): Increased from 420 to 800
                )
            )
            envelope = self._validate_envelope(spec, response.content)
            if envelope is None:
                repair = await self._attempt_repair(spec, response.content)
                envelope = repair
            if envelope is None:
                envelope = self._coerce_envelope(
                    spec,
                    response.content,
                    missing_marker="response_schema_validation_failed",
                )
            if envelope is None:
                envelope = _fallback_envelope(spec.workflow_id, ["response_schema_validation_failed"])
        except Exception as exc:
            llm_error = f"{type(exc).__name__}: {exc}"
            envelope = _fallback_envelope(spec.workflow_id, [llm_error])

        envelope = _enforce_brief_limit(envelope)
        persistence_error: str | None = None
        try:
            await self._persist(spec.workflow_id, envelope)
        except Exception as exc:
            # Memory persistence is best-effort and should not block workflow output.
            persistence_error = f"{type(exc).__name__}: {exc}"

        result = envelope["result"]
        return {
            "workflow": spec.workflow_id,
            "run_timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "json": result,
            "human_brief": envelope["human_brief"],
            "llm_error": llm_error,
            "persistence_error": persistence_error,
        }

    def _validate_envelope(self, spec: WorkflowSpec, content: dict[str, Any]) -> dict[str, Any] | None:
        try:
            parsed = spec.envelope_model.model_validate(content)
            return parsed.model_dump(mode="json")
        except ValidationError:
            return None

    def _coerce_envelope(
        self,
        spec: WorkflowSpec,
        content: dict[str, Any],
        missing_marker: str | None = None,
    ) -> dict[str, Any] | None:
        if not isinstance(content, dict):
            return None

        base = _fallback_envelope(spec.workflow_id, [])
        result_payload = content.get("result")
        if not isinstance(result_payload, dict):
            result_payload = content
        result_payload = _transform_result_for_workflow(spec.workflow_id, result_payload if isinstance(result_payload, dict) else {})

        merged_result = _deep_update(base["result"], result_payload if isinstance(result_payload, dict) else {})
        merged_brief = str(content.get("human_brief") or base["human_brief"])

        if spec.workflow_id == "live_referee":
            merged_result["action"] = _normalize_action(merged_result.get("action"))
            merged_result["status"] = _normalize_status(merged_result.get("status"))
        else:
            merged_result["status"] = _normalize_status(merged_result.get("status"))

        if missing_marker:
            missing_fields = merged_result.get("missing_fields")
            if not isinstance(missing_fields, list):
                missing_fields = []
            if missing_marker not in missing_fields:
                missing_fields.append(missing_marker)
            merged_result["missing_fields"] = missing_fields

        coerced = {"result": merged_result, "human_brief": merged_brief}
        return self._validate_envelope(spec, coerced)

    async def _attempt_repair(self, spec: WorkflowSpec, bad_content: dict[str, Any]) -> dict[str, Any] | None:
        repair_prompt = (
            "Your prior JSON did not validate. Return only valid JSON with keys result and human_brief. "
            "Do not add extra keys.\n"
            f"Prior JSON: {json.dumps(bad_content, default=str)[:1500]}"
        )
        try:
            repair = await self._llm.generate(
                LLMGenerateRequest(
                    messages=[
                        LLMMessage(role="system", content=_GLOBAL_RULES),
                        LLMMessage(role="user", content=repair_prompt),
                    ],
                    response_schema=spec.response_schema,
                    temperature=0.0,
                    max_tokens=600,  # FIX (BUG-03): Increased from 320 to 600
                )
            )
        except Exception:
            return None
        parsed = self._validate_envelope(spec, repair.content)
        if parsed is not None:
            return parsed
        return self._coerce_envelope(spec, repair.content, missing_marker="response_schema_validation_failed")

    async def _persist(self, workflow_id: str, envelope: dict[str, Any]) -> None:
        result = envelope.get("result") or {}
        status = str(result.get("status") or "INSUFFICIENT_DATA")
        confidence = 0.75 if status == "OK" else 0.45
        namespace = f"mem/translation/{workflow_id}-{int(datetime.now(timezone.utc).timestamp())}"
        await self._memory_store.add(
            MemoryRecordInput(
                namespace=namespace,
                content=json.dumps(envelope, default=str)[:5000],
                metadata=MemoryMetadata(
                    agent="translation",
                    strategy=workflow_id,
                    timeframe="intraday",
                    confidence=confidence,
                    ttl=86_400,
                ),
            )
        )


def _enforce_brief_limit(envelope: dict[str, Any]) -> dict[str, Any]:
    brief = str(envelope.get("human_brief") or "")
    lines = [line.strip() for line in brief.splitlines() if line.strip()]
    result = envelope.get("result") if isinstance(envelope.get("result"), dict) else {}
    status = str((result or {}).get("status") or "")
    if not lines or (status == "OK" and lines and lines[0].startswith("INSUFFICIENT_DATA")):
        lines = _auto_human_brief(result)
    envelope["human_brief"] = "\n".join(lines[:8])
    return envelope


def _deep_update(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in incoming.items():
        if key in out and isinstance(out[key], dict) and isinstance(value, dict):
            out[key] = _deep_update(out[key], value)
        else:
            out[key] = value
    return out


def _normalize_status(value: Any) -> str:
    raw = str(value or "").strip().upper()
    if raw in {"OK", "JOURNALED", "DONE", "SUCCESS"}:
        return "OK"
    return "INSUFFICIENT_DATA"


def _normalize_action(value: Any) -> str:
    raw = str(value or "").strip().upper()
    if raw in {"NO_TRADE", "WATCH", "CONSIDER"}:
        return raw
    return "NO_TRADE"


def _fallback_envelope(workflow_id: str, missing_fields: list[str]) -> dict[str, Any]:
    if workflow_id == "journal_automation":
        return {
            "result": {
                "status": "INSUFFICIENT_DATA",
                "trade": {
                    "market": "UNKNOWN",
                    "contract": {"expiry": "UNKNOWN", "strike": 0.0, "type": "CE"},
                    "entry_time": "UNKNOWN",
                    "exit_time": "UNKNOWN",
                    "entry_price": 0.0,
                    "exit_price": 0.0,
                    "bid": None,
                    "ask": None,
                    "spread_pct": None,
                    "planned_invalidation": None,
                    "planned_targets": [None, None],
                    "result": {"pnl": None, "r_multiple": None},
                },
                "tags": {
                    "setup": "UNKNOWN",
                    "entry_quality": "UNKNOWN",
                    "risk_quality": "UNKNOWN",
                    "exit_quality": "UNKNOWN",
                },
                "rule_breaks": [],
                "what_happened": "Insufficient data.",
                "one_fix_next_time": "Provide full trade, stop, and spread details before review.",
                "missing_fields": missing_fields,
            },
            "human_brief": "INSUFFICIENT_DATA: provide full trade details, invalidation, and bid/ask.",
        }

    if workflow_id == "live_referee":
        return {
            "result": {
                "status": "INSUFFICIENT_DATA",
                "timestamp": "UNKNOWN",
                "action": "NO_TRADE",
                "setup": "NONE",
                "direction_bias": "NEUTRAL",
                "key_level_in_play": {"name": "NONE", "price": None},
                "candidate_contract": {
                    "expiry": "UNKNOWN",
                    "strike": 0.0,
                    "type": "CE",
                    "spread_pct": None,
                    "volume": None,
                    "oi": None,
                },
                "entry_plan": {
                    "trigger_definition": "Insufficient data for conditional trigger.",
                    "entry_type": "NO_ENTRY",
                },
                "risk_plan": {
                    "invalidation_level": None,
                    "targets": [None, None],
                    "exit_fast_signal": "No defined invalidation.",
                },
                "checklist": {
                    "risk_ok": False,
                    "time_ok": False,
                    "spread_ok": False,
                    "trigger_ok": False,
                    "stop_defined": False,
                },
                "reasons": ["Missing required snapshot fields."],
                "missing_fields": missing_fields,
            },
            "human_brief": "INSUFFICIENT_DATA: provide time, risk stats, candles, key level action, and contract bid/ask.",
        }

    return {
        "result": {
            "status": "INSUFFICIENT_DATA",
            "summary_stats": {
                "num_trades": 0,
                "win_rate": None,
                "avg_r": None,
                "expectancy_r": None,
                "rule_adherence_rate": None,
            },
            "best_bucket": {
                "definition": {"setup": "UNKNOWN", "time_bucket": "UNKNOWN", "regime": "UNKNOWN"},
                "stats": {"num_trades": 0, "avg_r": None, "win_rate": None},
                "why_it_works": [],
            },
            "worst_leak": {
                "leak": "UNKNOWN",
                "frequency": 0,
                "impact": "Insufficient data.",
                "examples": [],
            },
            "next_week_constraints": [],
            "action_plan": ["Provide a complete trade table to run weekly review."],
            "missing_fields": missing_fields,
        },
        "human_brief": "INSUFFICIENT_DATA: provide date/time/setup/regime/spread/R/rule-break columns for each trade.",
    }


def _build_specs() -> dict[str, WorkflowSpec]:
    journal_schema = {
        "type": "object",
        "properties": {
            "result": {"type": "object"},
            "human_brief": {"type": "string"},
        },
        "required": ["result", "human_brief"],
        "additionalProperties": False,
    }

    live_schema = {
        "type": "object",
        "properties": {
            "result": {"type": "object"},
            "human_brief": {"type": "string"},
        },
        "required": ["result", "human_brief"],
        "additionalProperties": False,
    }

    weekly_schema = {
        "type": "object",
        "properties": {
            "result": {"type": "object"},
            "human_brief": {"type": "string"},
        },
        "required": ["result", "human_brief"],
        "additionalProperties": False,
    }

    return {
        "journal_automation": WorkflowSpec(
            workflow_id="journal_automation",
            task_prompt=(
                "TASK: POST-TRADE JOURNAL ENTRY.\n"
                "Return result JSON fields: status, trade, tags, rule_breaks, what_happened, one_fix_next_time, missing_fields.\n"
                "Journal contract:\n"
                "- trade.contract.type must be CE or PE\n"
                "- tags.setup must be BALANCE_BREAKOUT/REJECTION/CONTINUATION/OTHER/UNKNOWN\n"
                "- If invalidation or spread is unclear, use INSUFFICIENT_DATA.\n"
                "- one_fix_next_time must be exactly one sentence.\n"
                "- human_brief max 8 lines."
            ),
            result_model=JournalWorkflowResult,
            envelope_model=JournalEnvelope,
            response_schema=journal_schema,
        ),
        "live_referee": WorkflowSpec(
            workflow_id="live_referee",
            task_prompt=(
                "TASK: LIVE TRADE REFEREE. Decide only NO_TRADE, WATCH, or CONSIDER.\n"
                "All checklist gates for CONSIDER must be true: risk_ok, time_ok, spread_ok (<=0.30), trigger_ok, stop_defined.\n"
                "Return result JSON fields: status, timestamp, action, setup, direction_bias, key_level_in_play, "
                "candidate_contract, entry_plan, risk_plan, checklist, reasons, missing_fields.\n"
                "Do not output BUY NOW language.\n"
                "For CONSIDER, provide conditional candle-close entry and wrong-fast exit signal.\n"
                "human_brief max 8 lines."
            ),
            result_model=LiveRefWorkflowResult,
            envelope_model=LiveRefEnvelope,
            response_schema=live_schema,
        ),
        "weekly_review": WorkflowSpec(
            workflow_id="weekly_review",
            task_prompt=(
                "TASK: WEEKLY REVIEW (edge discovery + constraints).\n"
                "Assume input table columns: date, time, setup_tag, regime_tag, entry_quality, spread_pct, r_multiple, rule_breaks.\n"
                "Return result JSON fields: status, summary_stats, best_bucket, worst_leak, next_week_constraints, action_plan, missing_fields.\n"
                "Compute basic win-rate/avg-R/expectancy from provided rows only.\n"
                "Propose 1-3 constraints with measurable thresholds.\n"
                "human_brief max 8 lines and state the one most important change next week."
            ),
            result_model=WeeklyWorkflowResult,
            envelope_model=WeeklyEnvelope,
            response_schema=weekly_schema,
        ),
    }


def _transform_result_for_workflow(workflow_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    if workflow_id == "journal_automation":
        return _transform_journal(payload)
    if workflow_id == "live_referee":
        return _transform_live_referee(payload)
    return _transform_weekly_review(payload)


def _transform_journal(payload: dict[str, Any]) -> dict[str, Any]:
    out = dict(payload)
    trade = out.get("trade")
    if isinstance(trade, dict):
        entry = trade.get("entry")
        if isinstance(entry, dict):
            trade["entry_time"] = trade.get("entry_time") or str(entry.get("time") or "UNKNOWN")
            trade["entry_price"] = trade.get("entry_price") or _to_float(entry.get("price"), 0.0)
        exit_block = trade.get("exit")
        if isinstance(exit_block, dict):
            trade["exit_time"] = trade.get("exit_time") or str(exit_block.get("time") or "UNKNOWN")
            trade["exit_price"] = trade.get("exit_price") or _to_float(exit_block.get("price"), 0.0)
        contract = trade.get("contract")
        if isinstance(contract, dict):
            contract["expiry"] = contract.get("expiry") or "UNKNOWN"
            contract["strike"] = _to_float(contract.get("strike"), 0.0)
            contract["type"] = str(contract.get("type") or "CE").upper()
            trade["market"] = trade.get("market") or str(contract.get("underlying") or "UNKNOWN")
        targets = trade.get("targets")
        if isinstance(targets, list) and not trade.get("planned_targets"):
            trade["planned_targets"] = [_to_float(t, None) for t in targets[:2]]
        if not trade.get("planned_invalidation"):
            trade["planned_invalidation"] = _to_float(trade.get("stop_loss"), None)
        result = trade.get("result")
        if not isinstance(result, dict):
            result = {"pnl": None, "r_multiple": None}
        if result.get("pnl") is None:
            qty = _to_float((entry or {}).get("quantity"), 0.0) if isinstance(entry, dict) else 0.0
            pl_points = _to_float(trade.get("pl_points"), 0.0)
            result["pnl"] = round(pl_points * qty, 2) if qty and pl_points else None
        trade["result"] = result
        out["trade"] = trade

    tags = out.get("tags")
    if isinstance(tags, dict):
        execution_quality = str(tags.get("execution_quality") or "").upper()
        if "entry_quality" not in tags:
            tags["entry_quality"] = "OK" if execution_quality in {"GOOD", "OK"} else "UNKNOWN"
        if "risk_quality" not in tags:
            tags["risk_quality"] = "GOOD" if execution_quality in {"GOOD", "OK"} else "UNKNOWN"
        if "exit_quality" not in tags:
            tags["exit_quality"] = "DISCIPLINED" if execution_quality in {"GOOD", "OK"} else "UNKNOWN"
        out["tags"] = tags

    out["status"] = _normalize_status(out.get("status"))
    return out


def _transform_live_referee(payload: dict[str, Any]) -> dict[str, Any]:
    out = dict(payload)

    direction = str(out.get("direction_bias") or "").upper()
    if direction in {"BULLISH", "LONG"}:
        out["direction_bias"] = "LONG_BIAS"
    elif direction in {"BEARISH", "SHORT"}:
        out["direction_bias"] = "SHORT_BIAS"
    elif direction:
        out["direction_bias"] = direction

    key_level = out.get("key_level_in_play")
    if isinstance(key_level, str):
        token = key_level.strip().split(" ")
        name = token[0].upper() if token else "OTHER"
        price = _first_number(key_level)
        out["key_level_in_play"] = {"name": name, "price": price}

    contract = out.get("candidate_contract")
    if isinstance(contract, dict):
        symbol = str(contract.get("symbol") or "")
        if symbol and not contract.get("expiry"):
            m = re.search(r"(\\d{4}-\\d{2}-\\d{2})\\s+(\\d+(?:\\.\\d+)?)\\s+(CE|PE)", symbol, re.IGNORECASE)
            if m:
                contract["expiry"] = m.group(1)
                contract["strike"] = _to_float(m.group(2), 0.0)
                contract["type"] = m.group(3).upper()
        bid = _to_float(contract.get("bid"), 0.0)
        ask = _to_float(contract.get("ask"), 0.0)
        if not contract.get("spread_pct") and bid > 0 and ask > 0:
            mid = (bid + ask) / 2
            spread_pct = ((ask - bid) / mid) * 100 if mid > 0 else None
            contract["spread_pct"] = round(spread_pct, 4) if spread_pct is not None else None
        out["candidate_contract"] = contract

    entry_plan = out.get("entry_plan")
    if isinstance(entry_plan, dict):
        entry_type = str(entry_plan.get("entry_type") or entry_plan.get("type") or "NO_ENTRY").upper()
        if entry_type in {"CONDITIONAL_CANDLE_CLOSE", "CANDLE_CLOSE", "CLOSE_CONFIRMATION"}:
            entry_type = "CANDLE_CLOSE_CONFIRMATION"
        if entry_type not in {"CANDLE_CLOSE_CONFIRMATION", "PULLBACK_ENTRY", "NO_ENTRY"}:
            entry_type = "NO_ENTRY"
        entry_plan["entry_type"] = entry_type
        entry_plan["trigger_definition"] = str(
            entry_plan.get("trigger_definition")
            or entry_plan.get("trigger")
            or "Insufficient data for trigger."
        )
        out["entry_plan"] = entry_plan

    risk_plan = out.get("risk_plan")
    if isinstance(risk_plan, dict):
        risk_plan["invalidation_level"] = _to_float(
            risk_plan.get("invalidation_level"),
            _first_number(str(risk_plan.get("initial_stop") or "")),
        )
        if not isinstance(risk_plan.get("targets"), list):
            risk_plan["targets"] = [None, None]
        risk_plan["exit_fast_signal"] = str(
            risk_plan.get("exit_fast_signal")
            or risk_plan.get("wrong_fast_exit_signal")
            or "Exit on invalidation."
        )
        out["risk_plan"] = risk_plan

    out["action"] = _normalize_action(out.get("action"))
    out["status"] = _normalize_status(out.get("status"))
    return out


def _transform_weekly_review(payload: dict[str, Any]) -> dict[str, Any]:
    out = dict(payload)

    summary = out.get("summary_stats")
    if isinstance(summary, dict):
        if "num_trades" not in summary:
            summary["num_trades"] = int(_to_float(summary.get("total_trades"), 0))
        if "win_rate" not in summary and summary.get("win_rate_pct") is not None:
            summary["win_rate"] = _to_float(summary.get("win_rate_pct"), None)
        if "avg_r" not in summary and summary.get("avg_r_multiple") is not None:
            summary["avg_r"] = _to_float(summary.get("avg_r_multiple"), None)
        if "expectancy_r" not in summary and summary.get("expectancy_per_trade_R") is not None:
            summary["expectancy_r"] = _to_float(summary.get("expectancy_per_trade_R"), None)
        out["summary_stats"] = summary

    best = out.get("best_bucket")
    if isinstance(best, dict) and "definition" not in best:
        best_name = str(best.get("bucket_name") or "UNKNOWN")
        reason = str(best.get("reason") or "")
        out["best_bucket"] = {
            "definition": {
                "setup": best_name,
                "time_bucket": "UNKNOWN",
                "regime": "UNKNOWN",
            },
            "stats": {
                "num_trades": int(_to_float(best.get("sample_size"), 0)),
                "avg_r": _to_float(best.get("avg_r_multiple"), None),
                "win_rate": _to_float(best.get("win_rate_pct"), None),
            },
            "why_it_works": [reason] if reason else [],
        }

    leak = out.get("worst_leak")
    if isinstance(leak, dict) and "leak" not in leak:
        reason = str(leak.get("reason") or "No details.")
        out["worst_leak"] = {
            "leak": str(leak.get("leak_type") or "UNKNOWN"),
            "frequency": int(_to_float(leak.get("affected_trades"), 0)),
            "impact": reason,
            "examples": [reason],
        }

    constraints = out.get("next_week_constraints")
    if isinstance(constraints, list):
        normalized: list[dict[str, Any]] = []
        for row in constraints:
            if not isinstance(row, dict):
                continue
            normalized.append(
                {
                    "constraint": str(row.get("constraint") or row.get("description") or "UNKNOWN"),
                    "why": str(row.get("why") or row.get("rationale") or "Risk control"),
                    "how_to_measure": str(
                        row.get("how_to_measure")
                        or row.get("measurable_threshold")
                        or "Track in journal."
                    ),
                    "success_threshold": str(
                        row.get("success_threshold")
                        or row.get("measurable_threshold")
                        or ">= 80% adherence"
                    ),
                }
            )
        out["next_week_constraints"] = normalized
        if not out.get("action_plan") and normalized:
            out["action_plan"] = [x["constraint"] for x in normalized[:2]]

    out["status"] = _normalize_status(out.get("status"))
    return out


def _to_float(value: Any, default: float | None = 0.0) -> float | None:
    try:
        if value is None:
            return default
        return float(value)
    except Exception:
        return default


def _first_number(text: str) -> float | None:
    if not text:
        return None
    m = re.search(r"(-?\\d+(?:\\.\\d+)?)", text)
    if not m:
        return None
    try:
        return float(m.group(1))
    except Exception:
        return None


def _auto_human_brief(result: dict[str, Any]) -> list[str]:
    status = str(result.get("status") or "INSUFFICIENT_DATA")
    if status != "OK":
        missing = result.get("missing_fields")
        if isinstance(missing, list) and missing:
            return [f"INSUFFICIENT_DATA: missing {', '.join(str(x) for x in missing[:3])}"]
        return ["INSUFFICIENT_DATA: provide the required fields and rerun."]

    if "summary_stats" in result:
        stats = result.get("summary_stats") if isinstance(result.get("summary_stats"), dict) else {}
        return [
            f"Weekly review complete: {int(_to_float(stats.get('num_trades'), 0) or 0)} trades analyzed.",
            f"Win rate={stats.get('win_rate')} | Avg R={stats.get('avg_r')} | Expectancy={stats.get('expectancy_r')}",
            "Apply next_week_constraints in the next cycle and track adherence daily.",
        ]

    if "action" in result:
        action = result.get("action")
        setup = result.get("setup")
        return [
            f"Action={action} | Setup={setup}",
            "Use candle-close confirmation and wrong-fast invalidation discipline.",
        ]

    trade = result.get("trade") if isinstance(result.get("trade"), dict) else {}
    contract = trade.get("contract") if isinstance(trade.get("contract"), dict) else {}
    return [
        f"Journal captured: {trade.get('market', 'UNKNOWN')} {contract.get('strike', 'NA')} {contract.get('type', '')}",
        f"Entry {trade.get('entry_time', 'NA')} -> Exit {trade.get('exit_time', 'NA')}",
    ]
