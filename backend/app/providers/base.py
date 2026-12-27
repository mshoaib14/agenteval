"""Provider-neutral chat interface."""

import json
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from app.utils.redaction import redact_text

ErrorKind = Literal[
    "auth", "rate_limit", "timeout", "connection", "bad_request", "server", "refusal", "truncated", "invalid"
]
_RETRYABLE: set[str] = {"rate_limit", "timeout", "connection", "server"}


class ProviderError(Exception):
    def __init__(self, kind: ErrorKind, message: str, *, retryable: bool | None = None) -> None:
        super().__init__(redact_text(message)[:2000])
        self.kind = kind
        self.retryable = kind in _RETRYABLE if retryable is None else retryable


@dataclass(slots=True)
class ToolRequest:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(slots=True)
class ChatMessage:
    role: Literal["user", "assistant", "tool"]
    content: str = ""
    tool_requests: list[ToolRequest] = field(default_factory=list)
    tool_call_id: str | None = None
    is_error: bool = False
    # Native assistant content, replayed unchanged (reasoning blocks must not be edited).
    native: Any = None


@dataclass(slots=True)
class CompletionRequest:
    model: str
    messages: list[ChatMessage]
    system: str = ""
    max_tokens: int = 4096
    tools: list[dict[str, Any]] = field(default_factory=list)
    json_schema: dict[str, Any] | None = None
    effort: str | None = None
    temperature: float | None = None


@dataclass(slots=True)
class Completion:
    text: str
    tool_requests: list[ToolRequest]
    input_tokens: int
    output_tokens: int
    stop_reason: str | None
    model: str
    native: Any = None


class ChatProvider(Protocol):
    name: str

    async def complete(self, request: CompletionRequest) -> Completion: ...

    async def validate(self) -> str:
        """Make the cheapest authenticated call. Returns a message, or raises ProviderError."""
        ...

    async def aclose(self) -> None: ...


async def complete_json(provider: ChatProvider, request: CompletionRequest) -> tuple[dict[str, Any], Completion]:
    completion = await provider.complete(request)
    try:
        data = json.loads(completion.text)
    except ValueError as exc:
        raise ProviderError("invalid", "The model did not return valid JSON.", retryable=True) from exc
    if not isinstance(data, dict):
        raise ProviderError("invalid", "The model returned JSON that is not an object.", retryable=True)
    return data, completion


__all__ = [
    "ChatMessage",
    "ChatProvider",
    "Completion",
    "CompletionRequest",
    "ProviderError",
    "ToolRequest",
    "complete_json",
]
