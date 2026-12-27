"""Anthropic Messages API adapter."""

from typing import Any

import anthropic

from app.providers.base import ChatMessage, Completion, CompletionRequest, ProviderError, ToolRequest
from app.utils.outbound import guarded_client


def _to_native(messages: list[ChatMessage]) -> list[dict[str, Any]]:
    native: list[dict[str, Any]] = []
    for message in messages:
        if message.role == "tool":
            block: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": message.tool_call_id,
                "content": message.content,
            }
            if message.is_error:
                block["is_error"] = True
            # All results of one turn belong in a single user message.
            if native and native[-1]["role"] == "user" and isinstance(native[-1]["content"], list):
                native[-1]["content"].append(block)
            else:
                native.append({"role": "user", "content": [block]})
        elif message.native is not None:
            native.append({"role": "assistant", "content": message.native})
        else:
            native.append({"role": message.role, "content": message.content})
    return native


def translate_error(exc: anthropic.AnthropicError) -> ProviderError:
    match exc:
        case anthropic.APITimeoutError():
            return ProviderError("timeout", "Anthropic did not answer in time.")
        case anthropic.APIConnectionError():
            return ProviderError("connection", f"Could not reach the API: {exc.__cause__ or exc}")
        case anthropic.AuthenticationError() | anthropic.PermissionDeniedError():
            return ProviderError("auth", "The API key was rejected or lacks access to this model.")
        case anthropic.RateLimitError():
            return ProviderError("rate_limit", exc.message)
        case anthropic.APIStatusError() if exc.status_code >= 500:
            return ProviderError("server", f"The API returned {exc.status_code}.")
        case anthropic.APIStatusError():
            return ProviderError("bad_request", exc.message)
        case _:
            return ProviderError("invalid", str(exc))


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, base_url: str | None = None, *, http_client: Any = None) -> None:
        # Retries are the engine's job, so attempts are counted and shown in results.
        client = http_client or (guarded_client(timeout=120) if base_url else None)
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key, base_url=base_url, max_retries=0, timeout=120, http_client=client
        )

    async def complete(self, request: CompletionRequest) -> Completion:
        params: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_tokens,
            "messages": _to_native(request.messages),
        }
        if request.system:
            params["system"] = request.system
        if request.tools:
            params["tools"] = [
                {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "input_schema": tool["parameters"],
                }
                for tool in request.tools
            ]
        output_config: dict[str, Any] = {}
        if request.json_schema:
            output_config["format"] = {"type": "json_schema", "schema": request.json_schema}
        if request.effort:
            output_config["effort"] = request.effort
        if output_config:
            params["output_config"] = output_config
        # Server-side model fallbacks stay off on purpose: answering a refused case with a different
        # model would attribute that model's behaviour to the one being evaluated.
        try:
            response = await self._client.messages.create(**params)
        except anthropic.AnthropicError as exc:
            raise translate_error(exc) from exc

        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            category = getattr(details, "category", None)
            raise ProviderError("refusal", f"The model declined the request ({category or 'no category'}).")
        if response.stop_reason == "max_tokens":
            raise ProviderError("truncated", "The reply hit max_tokens before it was complete.")
        if response.stop_reason == "schema_enforcement_failed":
            raise ProviderError("invalid", "The reply did not match the requested schema.", retryable=True)
        calls = []
        if response.stop_reason == "tool_use":
            calls = [
                ToolRequest(block.id, block.name, dict(block.input))
                for block in response.content
                if block.type == "tool_use"
            ]
        texts = [block.text for block in response.content if block.type == "text"]
        usage = response.usage
        return Completion(
            # With structured output the last text block holds the JSON.
            text=(texts[-1] if texts else "") if request.json_schema else "".join(texts),
            tool_requests=calls,
            input_tokens=usage.input_tokens
            + (usage.cache_creation_input_tokens or 0)
            + (usage.cache_read_input_tokens or 0),
            output_tokens=usage.output_tokens,
            stop_reason=response.stop_reason,
            model=response.model,
            native=response.content,
        )

    async def validate(self) -> str:
        try:
            page = await self._client.models.list(limit=20)
        except anthropic.AnthropicError as exc:
            raise translate_error(exc) from exc
        return f"Key accepted. {len(page.data)} models listed."

    async def aclose(self) -> None:
        await self._client.close()
