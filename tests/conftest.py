from __future__ import annotations

import os


os.environ["STREAM_BACKEND"] = "in_memory"
os.environ["USE_SQL_WORKFLOW_REPO"] = "false"
os.environ["REDIS_URL"] = "redis://localhost:6379/15"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"

# Force tests to avoid live provider calls, even when a local .env contains real keys.
os.environ["GROWW_API_KEY"] = ""
os.environ["GROWW_ACCESS_TOKEN"] = ""
os.environ["GROWW_API_SECRET"] = ""
os.environ["GROWW_TOTP"] = ""
os.environ["MEM0_API_KEY"] = ""
os.environ["ZAI_API_KEY"] = ""
os.environ["E2B_API_KEY"] = ""

# Reset cached settings/runtime singletons between local test runs.
from shared.config import get_settings
from shared.runtime import get_bus, get_llm_client, get_market_data_provider, get_memory_store, get_sandbox_runner, get_workflow_repository

get_settings.cache_clear()
get_bus.cache_clear()
get_llm_client.cache_clear()
get_memory_store.cache_clear()
get_sandbox_runner.cache_clear()
get_market_data_provider.cache_clear()
get_workflow_repository.cache_clear()
