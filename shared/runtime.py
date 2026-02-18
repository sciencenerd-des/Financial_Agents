from __future__ import annotations

from functools import lru_cache

from shared.adapters.groww_connector import GrowwConnector
from shared.adapters.in_memory import InMemoryMemoryStore, MockLLMClient, MockMarketDataProvider, MockSandboxRunner
from shared.adapters.mem0_store import Mem0Store
from shared.adapters.sandbox_runner import E2BSandboxRunner
from shared.adapters.zai_client import ZAIClient
from shared.config import Settings, get_settings
from shared.messaging import InMemoryBus, MessageBus, RedisStreamsBus
from workflows.repository import InMemoryWorkflowRepository, SQLWorkflowRepository


@lru_cache(maxsize=1)
def get_bus() -> MessageBus:
    settings = get_settings()
    if settings.stream_backend == "redis_streams":
        return RedisStreamsBus(settings.redis_url)
    return InMemoryBus()


@lru_cache(maxsize=1)
def get_llm_client():
    settings = get_settings()
    if settings.zai_api_key:
        return ZAIClient(
            api_key=settings.zai_api_key,
            base_url=settings.zai_base_url,
            model=settings.zai_model,
            timeout_seconds=settings.default_timeout_seconds,
            max_retries=settings.max_retries,
        )
    return MockLLMClient()


@lru_cache(maxsize=1)
def get_memory_store():
    settings = get_settings()
    if settings.mem0_api_key:
        return Mem0Store(
            api_key=settings.mem0_api_key,
            base_url=settings.mem0_base_url,
            timeout_seconds=settings.default_timeout_seconds,
        )
    return InMemoryMemoryStore()


@lru_cache(maxsize=1)
def get_sandbox_runner():
    settings = get_settings()
    if settings.e2b_api_key:
        return E2BSandboxRunner(
            api_key=settings.e2b_api_key,
            base_url=settings.e2b_base_url,
            timeout_seconds=settings.default_timeout_seconds,
        )
    return MockSandboxRunner()


@lru_cache(maxsize=1)
def get_market_data_provider():
    settings = get_settings()
    has_groww_auth = bool(
        settings.groww_access_token
        or settings.groww_api_secret
        or settings.groww_totp
    )
    if settings.groww_api_key and has_groww_auth:
        return GrowwConnector(
            api_key=settings.groww_api_key,
            access_token=settings.groww_access_token,
            api_secret=settings.groww_api_secret,
            totp=settings.groww_totp,
            timeout_seconds=settings.default_timeout_seconds,
            max_retries=settings.max_retries,
        )
    return MockMarketDataProvider()


@lru_cache(maxsize=1)
def get_workflow_repository():
    settings = get_settings()
    if settings.use_sql_workflow_repo:
        return SQLWorkflowRepository(settings.database_url)
    return InMemoryWorkflowRepository()
