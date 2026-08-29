import json
import time
from collections.abc import AsyncGenerator

import httpx

from app.models.chat import ChatMessage
from app.core.response_cleaner import StreamingResponseCleaner, sanitize_response
from app.providers.base import AIProvider
from app.providers.capabilities import adapt_request_parameters
from app.providers.capabilities import get_model_capabilities
from app.providers.response_styles import COMPLETENESS_INSTRUCTION, STYLE_CONFIG
from app.providers.errors import AuthenticationError
from app.providers.retry import ProviderRetryPolicy


class ClaudeProvider(AIProvider):
    """Anthropic Messages API adapter behind the common provider interface."""

    def __init__(
        self,
        name: str,
        system_prompt: str,
        api_key: str,
        base_url: str,
        model: str,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> None:
        self.name = name
        self.system_prompt = system_prompt
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.messages_endpoint = self._normalize_messages_endpoint(self.base_url)
        self.retry_policy = ProviderRetryPolicy()

    @property
    def model_name(self) -> str:
        return self.model

    async def chat(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
    ) -> ChatMessage:
        return await self.generate(messages, discussion_style=discussion_style)

    async def generate(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
    ) -> ChatMessage:
        max_tokens = self._configured_max_tokens()
        effective = self._effective_parameters(max_tokens)
        start_time = time.perf_counter()

        payload = {
            "model": self.model,
            "system": self._system_prompt(discussion_style),
            "messages": self._build_messages(messages),
            "temperature": effective.get("temperature", self.temperature),
        }
        if max_tokens is not None:
            payload["max_tokens"] = effective.get(
                "max_tokens",
                self._provider_required_max_tokens(max_tokens),
            )

        async def request_message():
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.post(
                    self.messages_endpoint,
                    headers=self._headers(),
                    json=payload,
                )
                response.raise_for_status()
                return response.json()

        data = await self.retry_policy.run(
            request_message,
            provider_name=self.name,
            model=self.model,
        )

        content = sanitize_response(data)
        finish_reason = data.get("stop_reason")
        usage = data.get("usage", {})

        print()
        print("=" * 60)
        print(f"Provider: {self.name}")
        print(f"Model: {self.model}")
        print(f"Requested temperature: {self.temperature}")
        print(f"Effective temperature: {effective.get('temperature')}")
        print(f"Style: {discussion_style}")
        print(f"Latency: {time.perf_counter() - start_time:.2f}s")
        print(f"Prompt Tokens: {usage.get('input_tokens')}")
        print(f"Completion Tokens: {usage.get('output_tokens')}")
        print(f"Total Tokens: {self._total_tokens(usage)}")
        print(f"Finish Reason: {finish_reason}")
        print("=" * 60)
        print()

        if not content.strip():
            raise RuntimeError(f"{self.name} returned an empty response.")

        return ChatMessage(
            role="assistant",
            speaker=self.name,
            content=content.strip(),
            truncated=finish_reason == "max_tokens",
            finish_reason=finish_reason,
        )

    async def stream_chat(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncGenerator[dict, None]:
        requested_max_tokens = (
            max_tokens if max_tokens is not None else self._configured_max_tokens()
        )
        requested_temperature = self.temperature if temperature is None else temperature
        effective = self._effective_parameters(
            requested_max_tokens,
            requested_temperature=requested_temperature,
        )
        payload = {
            "model": self.model,
            "system": self._system_prompt(discussion_style),
            "messages": self._build_messages(messages),
            "temperature": effective.get("temperature", requested_temperature),
            "stream": True,
        }
        if requested_max_tokens is not None:
            payload["max_tokens"] = effective.get(
                "max_tokens",
                self._provider_required_max_tokens(requested_max_tokens),
            )

        content_parts: list[str] = []
        cleaner = StreamingResponseCleaner()
        finish_reason = None
        usage = {}

        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream(
                "POST",
                self.messages_endpoint,
                headers=self._headers(),
                json=payload,
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw_data = line.removeprefix("data:").strip()
                    if not raw_data or raw_data == "[DONE]":
                        continue
                    event = json.loads(raw_data)
                    event_type = event.get("type")
                    if event_type == "content_block_delta":
                        delta = event.get("delta", {}).get("text", "")
                        if delta:
                            cleaned_delta = cleaner.feed(delta)
                            if cleaned_delta:
                                content_parts.append(cleaned_delta)
                                yield {"type": "token", "content": cleaned_delta}
                    elif event_type == "message_delta":
                        finish_reason = event.get("delta", {}).get("stop_reason")
                        usage = event.get("usage", usage)
                    elif event_type == "message_stop":
                        finish_reason = finish_reason or "stop"

        tail = cleaner.finish()
        if tail:
            content_parts.append(tail)
            yield {"type": "token", "content": tail}
        content = "".join(content_parts).strip()
        if not content:
            raise RuntimeError(f"{self.name} returned an empty response.")

        print(f"Provider: {self.name}")
        print(f"Model: {self.model}")
        print(f"Prompt Tokens: {usage.get('input_tokens')}")
        print(f"Completion Tokens: {usage.get('output_tokens')}")
        print(f"Finish Reason: {finish_reason}")
        yield {
            "type": "done",
            "content": content,
            "finish_reason": finish_reason,
            "truncated": finish_reason == "max_tokens",
        }

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise AuthenticationError(
                f"{self.name} API key is not configured. "
                "Please add a user API key or set the server environment variable.",
                provider_name=self.name,
                model=self.model,
            )
        return {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

    def _configured_max_tokens(self) -> int | None:
        if getattr(self, "omit_output_token_parameter", False):
            if getattr(self, "werewolf_mode", False):
                return self._provider_required_max_tokens(None)
            return None
        requested = self.max_tokens
        if requested is None:
            style = getattr(self, "response_style", "normal")
            if style == "unlimited":
                return None
            requested = STYLE_CONFIG[style]["max_tokens"]
        if requested is None:
            return None
        adapted = adapt_request_parameters(
            model=self.model,
            provider_name=self.name,
            parameters={"max_tokens": requested},
        )
        return int(adapted.get("max_tokens", requested))

    def _provider_required_max_tokens(self, requested_max_tokens: int | None) -> int:
        if requested_max_tokens is not None:
            return requested_max_tokens
        capability = get_model_capabilities(
            self.model,
            self.name,
        ).get("max_tokens", {})
        return int(capability.get("max", capability.get("default", 8000)))

    def _effective_parameters(
        self,
        max_tokens: int | None,
        *,
        requested_temperature: float | None = None,
    ) -> dict:
        parameters = {
            "temperature": (
                self.temperature
                if requested_temperature is None
                else requested_temperature
            ),
        }
        if max_tokens is not None:
            parameters["max_tokens"] = max_tokens
        return adapt_request_parameters(
            model=self.model,
            provider_name=self.name,
            parameters=parameters,
        )

    def _system_prompt(self, discussion_style: str) -> str:
        if getattr(self, "omit_output_token_parameter", False):
            return "\n".join(
                [
                    f"You are {self.name}.",
                    self.system_prompt,
                    "You are playing Werewolf as a natural-language participant.",
                    "Speak naturally, completely, and only from visible game information.",
                    "Use short replies for simple situations and expand only when reasoning is needed.",
                    "Do not repeat points just to be longer, and do not stop mid-sentence due to a preset length.",
                    self._style_instruction(discussion_style),
                ]
            )
        style = getattr(self, "response_style", "normal")
        return "\n".join(
            [
                f"You are {self.name}.",
                self.system_prompt,
                "You are participating in a multi-agent discussion.",
                "Read previous messages carefully, add new reasoning, and avoid repetition.",
                STYLE_CONFIG[style]["instruction"],
                COMPLETENESS_INSTRUCTION,
                self._style_instruction(discussion_style),
            ]
        )

    def _style_instruction(self, discussion_style: str) -> str:
        if discussion_style == "debate":
            return "Discussion mode: DEBATE. Challenge assumptions and defend your view."
        if discussion_style == "brainstorm":
            return "Discussion mode: BRAINSTORM. Explore creative possibilities."
        return "Discussion mode: MEETING. Seek useful agreement and clear conclusions."

    def _build_messages(self, messages: list[ChatMessage]) -> list[dict[str, str]]:
        api_messages = []
        for message in messages:
            if message.role == "user":
                api_messages.append({"role": "user", "content": message.content})
            elif message.speaker == self.name:
                api_messages.append({"role": "assistant", "content": message.content})
            else:
                api_messages.append({
                    "role": "user",
                    "content": f"{message.speaker} said:\n\n{message.content}",
                })
        return api_messages

    @staticmethod
    def _extract_content(data: dict) -> str:
        parts = []
        for item in data.get("content", []):
            if item.get("type") == "text":
                parts.append(item.get("text", ""))
        return "".join(parts)

    @staticmethod
    def _total_tokens(usage: dict) -> int | None:
        input_tokens = usage.get("input_tokens")
        output_tokens = usage.get("output_tokens")
        if input_tokens is None or output_tokens is None:
            return None
        return input_tokens + output_tokens

    @staticmethod
    def _normalize_messages_endpoint(base_url: str) -> str:
        normalized = (base_url or "https://api.anthropic.com").rstrip("/")
        if normalized.endswith("/v1/messages"):
            return normalized
        if normalized.endswith("/v1"):
            return f"{normalized}/messages"
        if normalized.endswith("/messages"):
            return normalized
        return f"{normalized}/v1/messages"
