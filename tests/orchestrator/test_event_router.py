"""Unit tests for Cross-Agent Event Router."""
import pytest
from agents.orchestrator.event_router import EventRouter


@pytest.fixture
def router():
    return EventRouter()


class TestRegistration:

    def test_register_handler(self, router):
        async def handler(e): return "ok"
        router.register("test.topic", handler)
        assert "test.topic" in router.registered_topics

    def test_multiple_handlers(self, router):
        async def h1(e): return 1
        async def h2(e): return 2
        router.register("test.topic", h1)
        router.register("test.topic", h2)
        assert len(router.registered_topics) == 1


class TestRouting:

    @pytest.mark.asyncio
    async def test_routes_to_handler(self, router):
        results = []
        async def handler(e):
            results.append(e)
            return "processed"
        router.register("trade.plan", handler)
        out = await router.route_event("trade.plan", {"message_type": "new_plan"})
        assert len(results) == 1
        assert out == ["processed"]

    @pytest.mark.asyncio
    async def test_no_handler_returns_empty(self, router):
        results = await router.route_event("unknown.topic", {})
        assert results == []

    @pytest.mark.asyncio
    async def test_multiple_handlers_both_called(self, router):
        calls = []
        async def h1(e): calls.append("h1")
        async def h2(e): calls.append("h2")
        router.register("t", h1)
        router.register("t", h2)
        await router.route_event("t", {})
        assert calls == ["h1", "h2"]

    @pytest.mark.asyncio
    async def test_error_handler_doesnt_crash(self, router):
        async def bad(e): raise ValueError("boom")
        router.register("t", bad)
        results = await router.route_event("t", {})
        assert results == []  # error swallowed


class TestRouteLog:

    @pytest.mark.asyncio
    async def test_log_records_route(self, router):
        async def handler(e): return True
        router.register("trade.audit", handler)
        await router.route_event("trade.audit", {"message_type": "audit_result"})
        assert len(router.route_log) == 1
        assert router.route_log[0].source_topic == "trade.audit"


class TestSetupDefaults:

    def test_setup_wires_topics(self, router):
        async def noop(e): pass
        router.setup_default_routes(
            on_alert=noop, on_regime_change=noop,
            on_trade_plan=noop, on_audit_result=noop,
        )
        assert "perception.alerts" in router.registered_topics
        assert "market.regime" in router.registered_topics
        assert "trade.plan" in router.registered_topics
        assert "trade.audit" in router.registered_topics
