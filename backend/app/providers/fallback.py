from collections.abc import AsyncGenerator

from app.models.chat import ChatMessage
from app.providers.base import AIProvider
from app.providers.errors import (
    AuthenticationError,
    InvalidRequestError,
    ProviderError,
    normalize_provider_error,
    provider_model,
)


class FallbackProviderChain(AIProvider):
    """Provider-layer chain: primary first, deterministic fallbacks second."""

    def __init__(
        self,
        primary_provider: AIProvider,
        fallback_providers: list[AIProvider] | None = None,
    ) -> None:
        self.primary_provider = primary_provider
        self.fallback_providers = fallback_providers or []
        self.name = primary_provider.name
        self.role = getattr(primary_provider, "role", "")

    async def generate(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
    ) -> ChatMessage:
        last_error: ProviderError | None = None
        for index, provider in enumerate(self._providers()):
            try:
                reply = await provider.generate(messages, discussion_style=discussion_style)
                if index > 0:
                    reply.content = (
                        f"{self.primary_provider.name} temporarily unavailable, "
                        f"switched to {provider.name}.\n"
                        f"{self.primary_provider.name} 暂时不可用，已切换到 {provider.name}。\n\n"
                        f"{reply.content}"
                    )
                return reply
            except Exception as error:
                provider_error = normalize_provider_error(
                    error,
                    provider_name=provider.name,
                    model=provider_model(provider),
                )
                last_error = provider_error
                if not self._can_fallback(provider_error):
                    raise provider_error from error
                continue
        raise last_error or ProviderError("All providers failed.")

    async def stream_chat(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncGenerator[dict, None]:
        try:
            async for event in self.primary_provider.stream_chat(
                messages,
                discussion_style=discussion_style,
                temperature=temperature,
                max_tokens=max_tokens,
            ):
                yield event
            return
        except Exception as error:
            provider_error = normalize_provider_error(
                error,
                provider_name=self.primary_provider.name,
                model=provider_model(self.primary_provider),
            )
            if not self._can_fallback(provider_error):
                raise provider_error from error

        for provider in self.fallback_providers:
            try:
                notice = (
                    f"{self.primary_provider.name} temporarily unavailable, "
                    f"switched to {provider.name}.\n"
                    f"{self.primary_provider.name} 暂时不可用，已切换到 {provider.name}。\n\n"
                )
                yield {"type": "token", "content": notice}
                async for event in provider.stream_chat(
                    messages,
                    discussion_style=discussion_style,
                    temperature=temperature,
                    max_tokens=max_tokens,
                ):
                    if event.get("type") == "done":
                        event = {
                            **event,
                            "content": notice + event.get("content", ""),
                            "fallback_from": self.primary_provider.name,
                            "fallback_to": provider.name,
                        }
                    yield event
                return
            except Exception as error:
                provider_error = normalize_provider_error(
                    error,
                    provider_name=provider.name,
                    model=provider_model(provider),
                )
                if not self._can_fallback(provider_error):
                    raise provider_error from error
                continue
        raise provider_error

    def _providers(self) -> list[AIProvider]:
        return [self.primary_provider, *self.fallback_providers]

    @staticmethod
    def _can_fallback(error: ProviderError) -> bool:
        if isinstance(error, (AuthenticationError, InvalidRequestError)):
            return False
        return error.fallback_allowed
