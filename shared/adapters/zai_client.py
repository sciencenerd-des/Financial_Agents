from __future__ import annotations

import json
import uuid
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from shared.adapters.base import LLMClient
from shared.contracts import LLMGenerateRequest, LLMGenerateResponse
from shared.errors import ProviderError, ProviderTimeoutError, ValidationContractError


class ZAIClient(LLMClient):
    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout_seconds: int = 20,
        max_retries: int = 2,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._client = client
        self._owns_client = client is None

    def _get_client(self) -> httpx.AsyncClient:
        """Lazy initialization of HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self._timeout_seconds)
        return self._client

    async def close(self) -> None:
        """Close the HTTP client if we own it."""
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()

    @retry(
        reraise=True,
        wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
        stop=stop_after_attempt(3),
        retry=retry_if_exception_type((httpx.TimeoutException, ProviderTimeoutError)),
    )
    async def generate(self, request: LLMGenerateRequest) -> LLMGenerateResponse:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "X-Idempotency-Key": request.idempotency_key or str(uuid.uuid4()),
        }

        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [m.model_dump() for m in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            # GLM-5 can return only reasoning_content when thinking is enabled.
            # We need direct final content for deterministic agent outputs.
            "thinking": {"type": "disabled"},
        }

        if request.response_schema:
            # Z.AI chat completions supports json_object response formatting.
            payload["response_format"] = {"type": "json_object"}

        try:
            resp = await self._get_client().post(f"{self._base_url}/chat/completions", headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Z.AI request timed out") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Z.AI request failed: {exc}") from exc

        if resp.status_code >= 400:
            raise ProviderError(f"Z.AI HTTP {resp.status_code}: {resp.text}")

        data = resp.json()
        try:
            message = data["choices"][0]["message"]
            content = message.get("content")
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"Unexpected Z.AI payload: {data}") from exc

        if content in ("", None):
            finish_reason = None
            try:
                finish_reason = data["choices"][0].get("finish_reason")
            except Exception:
                pass
            raise ProviderError(
                f"Z.AI returned empty content (finish_reason={finish_reason}). "
                "Check model, max_tokens, and thinking settings."
            )

        parsed = self._parse_content(content)
        if request.response_schema and not isinstance(parsed, dict):
            raise ValidationContractError("Structured response expected dict content")

        return LLMGenerateResponse(content=parsed if isinstance(parsed, dict) else {"text": str(parsed)}, raw=data)

    @staticmethod
    def _parse_content(content: Any) -> Any:
        if isinstance(content, dict):
            return content
        if isinstance(content, list):
            text_parts = [part.get("text", "") for part in content if isinstance(part, dict)]
            merged = "\n".join(filter(None, text_parts))
            if not merged:
                return {"text": str(content)}
            content = merged
        if isinstance(content, str):
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                return {"text": content}
        return {"text": str(content)}
