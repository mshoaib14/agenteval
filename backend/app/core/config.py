"""Application settings, read once from the environment."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEV_SECRET_KEY = "dev-only-secret-key-change-me-dev-only-secret-key"  # noqa: S105
DEV_ENCRYPTION_KEY = "ZGV2LW9ubHktZW5jcnlwdGlvbi1rZXktMzItYnl0ZXM="


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="AGENTEVAL_", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    log_json: bool = True

    database_url: str = "postgresql+asyncpg://agenteval:agenteval@localhost:5432/agenteval"
    redis_url: str = "redis://localhost:6379/0"
    db_pool_size: int = 10

    # Signing key for access tokens, and Fernet key(s) for stored credentials.
    # Several comma-separated Fernet keys enable rotation: the first encrypts, all decrypt.
    secret_key: str = DEV_SECRET_KEY
    encryption_keys: Annotated[list[str], NoDecode] = [DEV_ENCRYPTION_KEY]
    access_token_ttl_seconds: int = 900
    refresh_token_ttl_days: int = 14
    cookie_secure: bool = False

    public_url: str = "http://localhost:3000"
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]
    registration_enabled: bool = True
    demo_mode: bool = False

    max_request_bytes: int = 10 * 1024 * 1024
    rate_limit_per_minute: int = 600
    auth_rate_limit_per_minute: int = 20
    trust_proxy_headers: bool = False

    # Outbound requests to user-supplied URLs. Private address ranges are always blocked unless the
    # host is listed in outbound_private_hosts. A non-empty outbound_allowed_hosts is an allowlist.
    outbound_allowed_hosts: Annotated[list[str], NoDecode] = []
    outbound_private_hosts: Annotated[list[str], NoDecode] = []
    outbound_allow_http: bool = False

    worker_max_jobs: int = 4
    max_case_concurrency: int = 20
    run_timeout_seconds: int = 7200
    run_stale_after_seconds: int = 120
    run_max_attempts: int = 3

    otel_exporter_otlp_endpoint: str | None = None
    otel_service_name: str = "agenteval"

    @field_validator(
        "cors_origins", "outbound_allowed_hosts", "outbound_private_hosts", "encryption_keys", mode="before"
    )
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def _refuse_dev_keys_in_production(self) -> "Settings":
        if self.environment == "production":
            if self.secret_key == DEV_SECRET_KEY or len(self.secret_key) < 32:
                raise ValueError("AGENTEVAL_SECRET_KEY must be a unique value of 32+ characters in production")
            if DEV_ENCRYPTION_KEY in self.encryption_keys or not self.encryption_keys:
                raise ValueError("AGENTEVAL_ENCRYPTION_KEYS must be set to your own Fernet key in production")
        return self

    port: int = Field(default=8000)


@lru_cache
def get_settings() -> Settings:
    return Settings()
