from __future__ import annotations

import json

import httpx
import pytest

from shared.adapters.groww_connector import GrowwConnector
from shared.adapters.mem0_store import Mem0Store
from shared.adapters.sandbox_runner import E2BSandboxRunner
from shared.adapters.zai_client import ZAIClient
from shared.contracts import LLMGenerateRequest, LLMMessage, MemoryMetadata, MemoryRecordInput, MemorySearchInput, SandboxExecutionInput
from shared.errors import ProviderTimeoutError


class FakeGrowwAPI:
    EXCHANGE_NSE = "NSE"
    EXCHANGE_BSE = "BSE"
    SEGMENT_FNO = "FNO"
    SEGMENT_CASH = "CASH"

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def get_quote(self, trading_symbol: str, exchange: str, segment: str, timeout: int | None = None) -> dict:
        if trading_symbol.endswith(("CE", "PE", "FUT")) and segment != self.SEGMENT_FNO:
            raise Exception("Wrong segment for trading symbol")
        self.calls.append(("get_quote", {"trading_symbol": trading_symbol, "exchange": exchange, "segment": segment}))
        return {"ltp": 22000, "change_pct": 0.2, "segment": segment}

    def get_option_chain(
        self,
        exchange: str,
        underlying: str,
        expiry_date: str,
        timeout: int | None = None,
    ) -> dict:
        self.calls.append(
            (
                "get_option_chain",
                {"exchange": exchange, "underlying": underlying, "expiry_date": expiry_date},
            )
        )
        return {"pcr": 1.0, "iv_percentile": 0.6}

    def get_instrument_by_exchange_and_trading_symbol(self, exchange: str, trading_symbol: str) -> dict:
        self.calls.append(("get_instrument", {"exchange": exchange, "trading_symbol": trading_symbol}))
        return {
            "exchange": exchange,
            "segment": self.SEGMENT_FNO if trading_symbol in {"NIFTY", "BANKNIFTY", "FINNIFTY"} else self.SEGMENT_CASH,
            "exchange_token": "26000",
        }


class FakeGrowwFeed:
    def __init__(self) -> None:
        self.subscriptions: list[dict] = []

    def subscribe_ltp(self, instrument_list: list[dict], on_data_received=None):
        self.subscriptions.extend(instrument_list)
        return {"ok": True}

    def get_ltp(self) -> dict:
        return {"NSE:FNO:26000": {"ltp": 22100.0}}


@pytest.mark.asyncio
async def test_zai_client_parses_structured_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        payload = json.loads(request.content.decode("utf-8"))
        assert payload["thinking"]["type"] == "disabled"
        assert payload["response_format"]["type"] == "json_object"
        body = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps({"strategy": "vertical", "confidence": 0.7})
                    }
                }
            ]
        }
        return httpx.Response(200, json=body)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    zai = ZAIClient(api_key="k", base_url="https://api.z.ai/api/paas/v4", model="glm-5", client=client)
    response = await zai.generate(
        LLMGenerateRequest(messages=[LLMMessage(role="user", content="hello")], response_schema={"type": "object"})
    )
    assert response.content["strategy"] == "vertical"


@pytest.mark.asyncio
async def test_zai_client_timeout_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    zai = ZAIClient(api_key="k", base_url="https://api.z.ai/api/paas/v4", model="glm-5", client=client)

    with pytest.raises(ProviderTimeoutError):
        await zai.generate(LLMGenerateRequest(messages=[LLMMessage(role="user", content="hello")]))


@pytest.mark.asyncio
async def test_mem0_store_crud_and_search() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/memories/") and request.method == "POST":
            return httpx.Response(200, json=[{"event_id": "evt1", "status": "PENDING"}])
        if request.url.path.endswith("/memories/search/") and request.method == "POST":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "m1",
                        "memory": "alpha",
                        "score": 0.9,
                        "metadata": {"agent": "shared", "namespace": "mem/shared/item", "confidence": 0.9, "ttl": 1000},
                    }
                ],
            )
        if "/memories/" in request.url.path and request.method in {"PUT", "DELETE"}:
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404, json={"error": "not found"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    store = Mem0Store(api_key="k", base_url="https://api.mem0.ai/v1", client=client)

    record = MemoryRecordInput(
        namespace="mem/shared/item",
        content="alpha",
        metadata=MemoryMetadata(agent="drafting", confidence=0.8, ttl=1000),
    )
    created = await store.add(record)
    assert created.memory_id == "evt1"

    found = await store.search(MemorySearchInput(namespace="mem/shared/*", query="alpha", limit=2))
    assert found[0].score == 0.9

    updated = await store.update("m1", record)
    assert updated.memory_id == "m1"

    deleted = await store.delete("m1")
    assert deleted is True


@pytest.mark.asyncio
async def test_e2b_runner_lifecycle() -> None:
    seen_delete = {"called": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/sandboxes") and request.method == "POST":
            return httpx.Response(200, json={"id": "sb1"})
        if request.url.path.endswith("/sandboxes/sb1/commands") and request.method == "POST":
            return httpx.Response(200, json={"stdout": "ok", "stderr": "", "exit_code": 0, "artifacts": []})
        if request.url.path.endswith("/sandboxes/sb1") and request.method == "DELETE":
            seen_delete["called"] = True
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404, json={"error": "not found"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    runner = E2BSandboxRunner(api_key="k", base_url="https://api.e2b.dev", client=client)
    result = await runner.execute(SandboxExecutionInput(task_id="t1", code_or_command="echo hi", language="bash"))
    assert result.status.value == "success"
    assert seen_delete["called"] is True


@pytest.mark.asyncio
async def test_groww_snapshot() -> None:
    fake_api = FakeGrowwAPI()
    connector = GrowwConnector(
        api_key="k",
        access_token="t",
        groww_api=fake_api,
        groww_feed=FakeGrowwFeed(),
    )

    snapshots = await connector.snapshot(["NIFTY"], expiry="2026-02-26")
    assert snapshots[0]["symbol"] == "NIFTY"
    assert snapshots[0]["option_chain"]["pcr"] == 1.0
    quote_calls = [c for c in fake_api.calls if c[0] == "get_quote"]
    option_chain_calls = [c for c in fake_api.calls if c[0] == "get_option_chain"]
    assert len(quote_calls) == 1
    assert quote_calls[0][1]["segment"] == fake_api.SEGMENT_FNO
    assert len(option_chain_calls) == 1
    assert option_chain_calls[0][1]["expiry_date"] == "2026-02-26"


@pytest.mark.asyncio
async def test_groww_stream_uses_feed_subscription() -> None:
    fake_api = FakeGrowwAPI()
    fake_feed = FakeGrowwFeed()
    connector = GrowwConnector(
        api_key="k",
        access_token="t",
        groww_api=fake_api,
        groww_feed=fake_feed,
    )

    stream = connector.stream(["NIFTY"], poll_interval_seconds=0)
    payload = await anext(stream)
    assert "ltp" in payload
    assert fake_feed.subscriptions[0]["exchange"] == "NSE"
    assert fake_feed.subscriptions[0]["segment"] == "FNO"


@pytest.mark.asyncio
async def test_groww_fetch_quote_derivative_symbol_uses_fno() -> None:
    fake_api = FakeGrowwAPI()
    connector = GrowwConnector(
        api_key="k",
        access_token="t",
        groww_api=fake_api,
        groww_feed=FakeGrowwFeed(),
    )
    quote = await connector.fetch_quote("NIFTY25000CE")
    assert quote["segment"] == "FNO"
