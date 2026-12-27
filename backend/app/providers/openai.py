"""OpenAI Chat Completions adapter. Also serves OpenAI-compatible endpoints through base_url."""

import json
from typing import Any

import openai

from app.providers.base import ChatMessage, Completion, CompletionRequest, ProviderError, ToolRequest
from app.utils.outbound import guarded_client


def _to_native(message: ChatMessage) -> dict[str, Any]:
    if message.role == "tool":
        return {"role": "tool", "tool_call_id": message.tool_call_id, "content": message.content}
    if message.role == "assistant" and message.tool_requests:
        return {
            "role": "assistant",
            "content": message.content or None,
            "tool_calls": [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
                }
                for call in message.tool_requests
            ],
        }
    return {"role": message.role, "content": message.content}


def translate_error(exc: openai.OpenAIError) -> ProviderError:
    match exc:
        case openai.APITimeoutError():
            return ProviderError("timeout", "OpenAI did not answer in time.")
        case openai.APIConnectionError():
            return ProviderError("connection", f"Could not reach the API: {exc.__cause__ or exc}")
        case openai.AuthenticationError() | openai.PermissionDeniedError():
            return ProviderError("auth", "The API key was rejected or lacks access to this model.")
        case openai.RateLimitError():
            # Running out of quota is also a 429, and waiting does not fix it.
            return ProviderError(
                "rate_limit", exc.message, retryable=getattr(exc, "code", None) != "insufficient_quota"
            )
        case openai.APIStatusError() if exc.status_code >= 500:
            return ProviderError("server", f"The API returned {exc.status_code}.")
        case openai.APIStatusError():
            return ProviderError("bad_request", exc.message)
        case _:
            return ProviderError("invalid", str(exc))


class OpenAIProvider:
    name = "openai"

    def __init__(self, api_key: str, base_url: str | None = None, *, http_client: Any = None) -> None:
        # Retries are the engine's job, so attempts are counted and shown in results.
        # A custom base URL is user input and goes through the guarded transport.
        client = http_client or (guarded_client(timeout=120) if base_url else None)
        self._client = openai.AsyncOpenAI(
            api_key=api_key, base_url=base_url, max_retries=0, timeout=120, http_client=client
        )

    async def complete(self, request: CompletionRequest) -> Completion:
        messages: list[dict[str, Any]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        messages.extend(_to_native(message) for message in request.messages)
        params: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            "max_completion_tokens": request.max_tokens,
        }
        if request.tools:
            params["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool.get("description", ""),
                        "parameters": tool["parameters"],
                    },
                }
                for tool in request.tools
            ]
        if request.json_schema:
            params["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "result", "strict": True, "schema": request.json_schema},
            }
        if request.temperature is not None:
            params["temperature"] = request.temperature
        if request.effort:
            params["reasoning_effort"] = request.effort
        try:
            response = await self._client.chat.completions.create(**params)
        except openai.OpenAIError as exc:
            raise translate_error(exc) from exc

        if not response.choices:
            raise ProviderError("invalid", "The API returned no choices.")
        choice = response.choices[0]
        if choice.message.refusal:
            raise ProviderError("refusal", choice.message.refusal)
        if choice.finish_reason == "content_filter":
            raise ProviderError("refusal", "The provider's content filter blocked the reply.")
        if choice.finish_reason == "length":
            raise ProviderError("truncated", "The reply hit max_tokens before it was complete.")
        calls = []
        for call in choice.message.tool_calls or []:
            if call.type != "function":
                continue
            try:
                arguments = json.loads(call.function.arguments or "{}")
            except ValueError as exc:
                raise ProviderError("invalid", f"Tool call {call.function.name} had invalid JSON.") from exc
            calls.append(ToolRequest(call.id, call.function.name, arguments))
        usage = response.usage
        return Completion(
            text=choice.message.content or "",
            tool_requests=calls,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            stop_reason=choice.finish_reason,
            model=response.model,
        )

    async def validate(self) -> str:
        try:
            models = await self._client.models.list()
        except openai.OpenAIError as exc:
            raise translate_error(exc) from exc
        return f"Key accepted. {len(models.data)} models available."

    async def aclose(self) -> None:
        await self._client.close()
