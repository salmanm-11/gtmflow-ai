"""Application settings. Every secret comes from the environment, never from code."""

import hashlib
import os
from functools import lru_cache
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_DEFAULT_SECRET = "dev-only-secret-change-me"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    app_mode: Literal["demo", "live"] = "demo"
    # The only workspace allowed to use live credentials (they are deployment-wide secrets).
    live_workspace_slug: str = ""

    database_url: str = "postgresql+psycopg://gtmflow:gtmflow@localhost:5432/gtmflow"
    db_pool_size: int = 10
    redis_url: str = "redis://localhost:6379/0"
    # celery = separate workers; inline = in-process threads (single-service deployments);
    # eager = synchronous (tests).
    task_mode: Literal["celery", "inline", "eager"] = "celery"

    secret_key: str = INSECURE_DEFAULT_SECRET
    session_ttl_hours: int = 12
    cookie_secure: bool = False
    allow_registration: bool = True
    cors_origins: str = "http://localhost:5173,http://localhost:3080"
    frontend_url: str = "http://localhost:3080"
    public_api_url: str = "http://localhost:8000"
    login_rate_limit_per_minute: int = 10

    gemini_api_key: str = ""
    gemini_model: str = "gemini-helium"
    gemini_timeout_seconds: float = 60.0
    gemini_max_retries: int = 3
    # Google Search grounding is not included in the Gemini free tier.
    gemini_grounding: bool = True
    gemini_monthly_budget_usd: float = 10.0
    gemini_input_price_per_mtok: float = 1.50
    gemini_output_price_per_mtok: float = 7.50
    ai_cache_ttl_seconds: int = 86400

    hubspot_access_token: str = ""
    hubspot_client_secret: str = ""
    hubspot_base_url: str = "https://api.hubapi.com"
    hubspot_api_version: str = "2026-09"

    slack_webhook_url: str = ""

    log_level: str = "INFO"
    metrics_token: str = ""
    cron_secret: str = ""  # protects /api/v1/cron, which replaces the scheduler on serverless hosts
    static_dir: str = ""  # serve the built frontend from this folder (single-service deployments)
    max_upload_mb: int = 10
    max_import_rows: int = Field(default=50_000, ge=1)

    @model_validator(mode="before")
    @classmethod
    def _vercel_defaults(cls, data: dict[str, Any]) -> dict[str, Any]:
        """On Vercel, only DATABASE_URL has to be set. Explicit settings still win."""
        if not os.environ.get("VERCEL"):
            return data
        site = f"https://{os.environ.get('VERCEL_PROJECT_PRODUCTION_URL') or os.environ.get('VERCEL_URL', 'localhost')}"
        defaults: dict[str, Any] = {
            "environment": "production", "task_mode": "eager", "cookie_secure": True, "db_pool_size": 3,
            "frontend_url": site, "public_api_url": site, "redis_url": "",  # optional cache
            "max_upload_mb": 4,  # Vercel rejects larger requests
        }
        if url := data.get("database_url"):  # the URL holds a random password, so the derived key is secret and stable
            defaults["secret_key"] = hashlib.sha256(f"gtmflow-secret-key:{url}".encode()).hexdigest()
        return defaults | {k: v for k, v in data.items() if v != ""}

    @field_validator("database_url")
    @classmethod
    def _driver(cls, value: str) -> str:
        """Accept the postgres:// URLs that managed providers hand out."""
        value = value.strip()
        if ".neon.tech" in value:  # Neon's pooler rejects the timeout settings the app sends; use the direct host
            value = value.replace("-pooler.", ".", 1)
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value[len(prefix) :]
        return value

    @model_validator(mode="after")
    def _production_guards(self) -> "Settings":
        if self.environment == "production" and (
            self.secret_key == INSECURE_DEFAULT_SECRET or len(self.secret_key) < 32
        ):
            raise ValueError("SECRET_KEY must be a random value of at least 32 characters")
        return self

    @property
    def psycopg_url(self) -> str:
        return self.database_url.replace("postgresql+psycopg://", "postgresql://")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
