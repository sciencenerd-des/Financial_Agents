from __future__ import annotations

from shared.adapters.base import LLMClient, MemoryStore
from shared.contracts import (
    AgentName,
    LLMGenerateRequest,
    LLMMessage,
    MemoryMetadata,
    MemoryRecordInput,
    NarrativePayload,
    Priority,
    TranslationNarrateRequest,
    TranslationNarrateResponse,
    new_event,
)
from shared.messaging import MessageBus


class TranslationService:
    def __init__(self, llm: LLMClient, memory_store: MemoryStore, bus: MessageBus) -> None:
        self._llm = llm
        self._memory_store = memory_store
        self._bus = bus

    async def narrate(self, request: TranslationNarrateRequest) -> TranslationNarrateResponse:
        llm = await self._llm.generate(
            LLMGenerateRequest(
                messages=[
                    LLMMessage(
                        role="system",
                        content=(
                            "You are a financial translation agent. Produce concise JSON with keys: "
                            "summary, details, actions."
                        ),
                    ),
                    LLMMessage(role="user", content=f"Audience={request.audience}; context={request.context}"),
                ],
                temperature=0.2,
                max_tokens=1000,
            )
        )

        content = llm.content
        summary = str(content.get("summary") or "Decision summary unavailable")
        details = str(content.get("details") or f"Context: {request.context}")
        actions_raw = content.get("actions") or ["Review workflow details", "Confirm risk controls"]
        actions = [str(x) for x in actions_raw]

        narrative = NarrativePayload(
            audience=request.audience,
            summary=summary,
            details=details,
            actions=actions,
        )

        event = new_event(
            source_agent=AgentName.TRANSLATION,
            target_agent="external",
            topic="report.narrative",
            correlation_id=request.correlation_id,
            payload=narrative.model_dump(mode="json"),
            confidence=0.75,
            priority=Priority.NORMAL,
        )
        await self._bus.publish(event.topic, event)

        await self._memory_store.add(
            MemoryRecordInput(
                namespace=f"mem/translation/{narrative.narrative_id}",
                content=f"{request.audience} narrative: {narrative.summary}",
                metadata=MemoryMetadata(
                    agent=AgentName.TRANSLATION.value,
                    strategy="narrative",
                    confidence=0.75,
                    ttl=86_400,
                ),
            )
        )

        return TranslationNarrateResponse(
            correlation_id=request.correlation_id,
            event=event,
            narrative=narrative,
        )
