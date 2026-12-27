import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import Field, SecretStr, field_validator, model_validator

from app.schemas.common import Name, Out, Schema

SecretValue = Annotated[SecretStr, Field(min_length=1, max_length=8192)]
WebhookEvent = Literal["run.completed", "run.failed", "run.cancelled", "regression.detected"]


class Price(Schema):
    """USD per million tokens."""

    input: float = Field(ge=0)
    output: float = Field(ge=0)


class ProviderSettings(Schema):
    prices: dict[str, Price] = Field(default_factory=dict)
    # HTTP endpoints only: set when repeating a request cannot repeat a side effect.
    retry_safe: bool = False


class ProviderIn(Schema):
    name: Name
    kind: Literal["openai", "anthropic", "http"]
    base_url: str | None = Field(default=None, max_length=2048)
    default_model: str | None = Field(default=None, max_length=120)
    config: ProviderSettings = Field(default_factory=ProviderSettings)
    secret: SecretValue | None = None

    @field_validator("base_url", "default_model")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value or None


class ProviderUpdate(Schema):
    name: Name | None = None
    base_url: str | None = Field(default=None, max_length=2048)
    default_model: str | None = Field(default=None, max_length=120)
    config: ProviderSettings | None = None
    # Leave out to keep the stored credential.
    secret: SecretValue | None = None


class ProviderOut(Out):
    id: uuid.UUID
    name: str
    kind: str
    base_url: str | None
    default_model: str | None
    config: ProviderSettings
    secret_hint: str | None = None
    status: str
    status_message: str | None
    last_checked_at: datetime | None
    created_at: datetime


class IntegrationIn(Schema):
    name: Name
    kind: Literal["langfuse", "deepeval", "ragas", "promptfoo", "github", "mcp"]
    config: dict[str, Any] = Field(default_factory=dict)
    secret: SecretValue | None = None
    enabled: bool = True

    @model_validator(mode="after")
    def _known_settings(self) -> "IntegrationIn":
        self.config = check_config(self.kind, self.config)
        if self.kind in ("langfuse", "github") and self.secret is None:
            raise ValueError("This integration needs a credential")
        return self


class LangfuseConfig(Schema):
    public_key: str = Field(min_length=1, max_length=200)
    host: str = Field(default="https://cloud.langfuse.com", max_length=2048)


class GitHubConfig(Schema):
    repository: str | None = Field(default=None, pattern=r"^[\w.-]+/[\w.-]+$", max_length=200)


class McpConfig(Schema):
    url: str = Field(min_length=1, max_length=2048)
    # Tools an administrator has approved for test calls. Empty means discovery only.
    allowed_tools: list[str] = Field(default_factory=list, max_length=100)
    is_test_environment: bool = False


class NoConfig(Schema):
    pass


_CONFIGS: dict[str, type[Schema]] = {"langfuse": LangfuseConfig, "github": GitHubConfig, "mcp": McpConfig}


def check_config(kind: str, config: dict[str, Any]) -> dict[str, Any]:
    return _CONFIGS.get(kind, NoConfig).model_validate(config).model_dump(mode="json")


class IntegrationUpdate(Schema):
    name: Name | None = None
    config: dict[str, Any] | None = None
    secret: SecretValue | None = None
    enabled: bool | None = None


class IntegrationOut(Out):
    id: uuid.UUID
    name: str
    kind: str
    config: dict[str, Any]
    enabled: bool
    secret_hint: str | None = None
    status: str
    status_message: str | None
    last_checked_at: datetime | None
    discovered: dict[str, Any]
    created_at: datetime


class McpCall(Schema):
    tool: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class McpImport(Schema):
    """Copy discovered tools into a new project version as simulated tools."""

    project_id: uuid.UUID
    version_label: str = Field(min_length=1, max_length=80)
    base_version_id: uuid.UUID | None = None
    tools: list[str] = Field(min_length=1, max_length=64)


class ValidationOut(Out):
    status: str
    message: str


class WebhookIn(Schema):
    name: Name
    url: str = Field(min_length=1, max_length=2048)
    events: list[WebhookEvent] = Field(min_length=1)
    enabled: bool = True


class WebhookOut(Out):
    id: uuid.UUID
    name: str
    url: str
    events: list[str]
    enabled: bool
    created_at: datetime


class WebhookCreated(WebhookOut):
    # Shown once. Use it to verify X-AgentEval-Signature.
    signing_secret: str


class DeliveryOut(Out):
    id: uuid.UUID
    event: str
    status: str
    attempts: int
    response_status: int | None
    error: str | None
    created_at: datetime
    delivered_at: datetime | None
