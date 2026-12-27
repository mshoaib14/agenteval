from app.core.exceptions import InvalidInputError
from app.models.enums import ProviderKind
from app.providers.anthropic import AnthropicProvider
from app.providers.base import ChatProvider
from app.providers.openai import OpenAIProvider

DEFAULT_JUDGE_MODELS = {ProviderKind.ANTHROPIC: "claude-opus-5-6"}


def build_chat_provider(kind: str, api_key: str | None, base_url: str | None) -> ChatProvider:
    if not api_key:
        raise InvalidInputError("This provider has no API key. Add one under Integrations.")
    match kind:
        case ProviderKind.OPENAI:
            return OpenAIProvider(api_key, base_url)
        case ProviderKind.ANTHROPIC:
            return AnthropicProvider(api_key, base_url)
        case _:
            raise InvalidInputError(f"{kind} is not a chat model provider.")
