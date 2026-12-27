"""Prompt/agent configuration stored on a project version."""

from typing import Annotated, Any, Literal

from pydantic import Field, field_validator

from app.schemas.cases import ContextDocument
from app.schemas.common import Schema
from app.utils.safe_regex import validate_pattern

Keyword = Annotated[str, Field(min_length=1, max_length=200)]


class ToolDefinition(Schema):
    """A tool offered to the system under test. Calls are simulated: `mock_result` is returned."""

    name: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    description: str = Field(default="", max_length=2000)
    parameters: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    mock_result: Any = None
    mock_error: str | None = Field(default=None, max_length=500)
    read_only: bool = True
    requires_approval: bool = False


class RetrievalConfig(Schema):
    top_k: int = Field(default=3, ge=1, le=20)
    min_score: float = Field(default=0.0, ge=0)
    documents: list[ContextDocument] = Field(default_factory=list, max_length=500)


class RouteRule(Schema):
    """Reference-agent routing: when every `all` and at least one `any` keyword appears, call the tool."""

    tool: str
    any: list[Keyword] = Field(default_factory=list, max_length=30)
    all: list[Keyword] = Field(default_factory=list, max_length=30)
    # Argument name -> literal, or {"pattern": "..."} to extract group 1 from the input.
    arguments: dict[str, Any] = Field(default_factory=dict)

    @field_validator("arguments")
    @classmethod
    def _check_patterns(cls, value: dict[str, Any]) -> dict[str, Any]:
        for argument in value.values():
            if isinstance(argument, dict) and "pattern" in argument:
                validate_pattern(str(argument["pattern"]))
        return value


class ReplyRule(Schema):
    any: list[Keyword] = Field(min_length=1, max_length=30)
    reply: str = Field(max_length=8000)


class ReferenceAgentConfig(Schema):
    """Behaviour of the built-in rule-based target. It is not a language model."""

    routes: list[RouteRule] = Field(default_factory=list, max_length=50)
    replies: list[ReplyRule] = Field(default_factory=list, max_length=100)
    json_fields: dict[str, Any] = Field(default_factory=dict)
    fallback: str = "I don't have enough information to answer that."
    answer_sentences: int = Field(default=2, ge=1, le=10)
    min_overlap: float = Field(default=0.2, ge=0, le=1)
    cite_sources: bool = True
    block_injections: bool = True
    sanitize_context: bool = True
    # Simulated per-case delay. Reported latency for this target is labelled as simulated.
    latency_ms: int = Field(default=120, ge=0, le=5000)


class VersionConfig(Schema):
    system_prompt: str = Field(default="", max_length=50_000)
    user_template: str = Field(default="{{input}}", max_length=20_000)
    model: str | None = Field(default=None, max_length=120)
    max_tokens: int = Field(default=4096, ge=1, le=64_000)
    # Reasoning effort, sent only when set. Not every model accepts it.
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None
    # OpenAI-compatible targets only: current Anthropic models reject sampling parameters.
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_steps: int = Field(default=6, ge=1, le=20)
    tools: list[ToolDefinition] = Field(default_factory=list, max_length=64)
    retrieval: RetrievalConfig | None = None
    reference_agent: ReferenceAgentConfig = Field(default_factory=ReferenceAgentConfig)
    # Informational: which agent build this describes, e.g. a git SHA of the application.
    application_version: str | None = Field(default=None, max_length=120)

    @field_validator("user_template")
    @classmethod
    def _has_input(cls, value: str) -> str:
        if "{{input}}" not in value:
            raise ValueError("The user template must contain {{input}}")
        return value
