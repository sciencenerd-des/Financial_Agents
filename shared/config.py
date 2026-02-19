from __future__ import annotations

import os
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "dev"
    service_name: str = "financial-agents"

    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    database_url: str = "sqlite+aiosqlite:///./workflows.db"
    use_sql_workflow_repo: bool = False

    stream_backend: str = "in_memory"

    zai_api_key: str = ""
    zai_base_url: str = "https://api.z.ai/api/paas/v4"
    zai_model: str = "glm-5"

    e2b_api_key: str = ""
    e2b_base_url: str = "https://api.e2b.dev"

    mem0_api_key: str = ""
    mem0_base_url: str = "https://api.mem0.ai/v1"

    groww_api_key: str = ""
    groww_access_token: str = ""
    groww_api_secret: str = ""
    groww_totp: str = ""

    default_timeout_seconds: int = Field(default=20, ge=1)
    max_retries: int = Field(default=2, ge=0, le=10)

    max_net_delta: float = 1500.0
    max_net_vega_pct: float = 0.03
    max_margin_utilization: float = 0.65
    daily_loss_stop_pct: float = 0.02


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
