from openai import AsyncOpenAI
import time

from app.models.chat import ChatMessage
from app.core.response_cleaner import StreamingResponseCleaner, sanitize_response
from app.providers.base import AIProvider
from app.providers.capabilities import adapt_request_parameters
from app.providers.capabilities import get_model_capabilities
from app.providers.response_styles import (
    COMPLETENESS_INSTRUCTION,
    KIMI_COMPLETENESS_INSTRUCTION,
    KIMI_STYLE_TOKEN_LIMITS,
    STYLE_CONFIG,
)
from app.providers.errors import AuthenticationError
from app.providers.retry import ProviderRetryPolicy


LEAKED_PLANNING_PHRASES = (
    "my role:",
    "my role is",
    "let me think",
    "points where i agree",
    "draft:",
    "i need to",
)


def _response_content(response) -> str | None:
    """Return only provider-designated visible content, never reasoning data."""

    return sanitize_response(response)


def _contains_internal_planning(content: str) -> bool:
    normalized = content.casefold()
    return any(phrase in normalized for phrase in LEAKED_PLANNING_PHRASES)



class OpenAICompatibleProvider(AIProvider):
    """
    Provider for OpenAI-compatible APIs.
    """



    def __init__(
        self,
        name: str,
        system_prompt: str,
        api_key: str,
        base_url: str,
        model: str,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        capabilities: dict | None = None,
        supports_streaming: bool = True,
        supports_system_prompt: bool = True,
    ) -> None:


        self.name = name
        self.system_prompt = system_prompt

        self.model = model

        self.temperature = temperature
        self.max_tokens = max_tokens
        self.capabilities = capabilities
        self.supports_streaming = supports_streaming
        self.supports_system_prompt = supports_system_prompt
        self.retry_policy = ProviderRetryPolicy()



        self.api_key_configured = bool(api_key)
        self.client = AsyncOpenAI(
            api_key=api_key or "__missing_api_key__",
            base_url=base_url,
        )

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
        self._ensure_api_key_configured()


        max_tokens = self._configured_max_tokens()
        api_messages = self._build_messages(
            messages,
            discussion_style,
            max_tokens=max_tokens,
        )

        effective_parameters = self._adapt_request_parameters(
            self._request_parameters(
                temperature=self.temperature,
                max_tokens=max_tokens,
            ),
        )
        effective_temperature = effective_parameters.get(
            "temperature"
        )
        token_parameter = (
            "max_completion_tokens"
            if "max_completion_tokens" in effective_parameters
            else "max_tokens" if "max_tokens" in effective_parameters else "none"
        )


        start_time = time.perf_counter()



        response = (
            await self._retry_policy().run(
                lambda: self.client.chat.completions.create(
                    model=self.model,
                    messages=api_messages,
                    **effective_parameters,
                ),
                provider_name=self.name,
                model=self.model,
            )
        )



        content = _response_content(response)



        elapsed = (
            time.perf_counter()
            - start_time
        )



        usage = getattr(
            response,
            "usage",
            None,
        )


        prompt_tokens = getattr(
            usage,
            "prompt_tokens",
            None,
        )


        completion_tokens = getattr(
            usage,
            "completion_tokens",
            None,
        )


        total_tokens = getattr(
            usage,
            "total_tokens",
            None,
        )

        finish_reason = getattr(
            response.choices[0],
            "finish_reason",
            None,
        )



        print()
        print("=" * 60)

        print(
            f"Provider: {self.name}"
        )

        print(
            f"Model: {self.model}"
        )

        print(
            f"Requested temperature: {self.temperature}"
        )

        print(
            f"Effective temperature: {effective_temperature}"
        )

        print(
            f"Token Parameter: {token_parameter}"
        )

        print(
            f"Style: {discussion_style}"
        )

        print(
            f"Latency: {elapsed:.2f}s"
        )

        print(
            f"Prompt Tokens: {prompt_tokens}"
        )

        print(
            f"Completion Tokens: {completion_tokens}"
        )

        print(
            f"Total Tokens: {total_tokens}"
        )

        print(
            f"Finish Reason: {finish_reason}"
        )

        print("=" * 60)
        print()




        # Empty response recovery

        if not content or not content.strip():

            retry_messages = [
                *api_messages,
                {
                    "role": "user",
                    "content": (
                        "Your previous response was empty.\n"
                        "你之前的回复为空。\n"
                        "Continue the discussion now.\n"
                        "请立即继续讨论。\n"
                        "Provide a substantive answer.\n"
                        "请提供有实质内容的回答。"
                    ),
                },
            ]


            retry_response = (
                await self._retry_policy().run(
                    lambda: self.client.chat.completions.create(
                        model=self.model,
                        messages=retry_messages,
                        **effective_parameters,
                    ),
                    provider_name=self.name,
                    model=self.model,
                )
            )


            content = _response_content(retry_response)

            retry_usage = getattr(
                retry_response,
                "usage",
                None,
            )
            finish_reason = getattr(
                retry_response.choices[0],
                "finish_reason",
                None,
            )

            print("Retry: empty response / 重试：空回复")
            print(f"Provider: {self.name}")
            print(f"Model: {self.model}")
            print(f"Requested temperature: {self.temperature}")
            print(f"Effective temperature: {effective_temperature}")
            print(
                "Prompt Tokens: "
                f"{getattr(retry_usage, 'prompt_tokens', None)}"
            )
            print(
                "Completion Tokens: "
                f"{getattr(retry_usage, 'completion_tokens', None)}"
            )
            print(
                f"Finish Reason: {finish_reason}"
            )




        if not content or not content.strip():

            raise RuntimeError(
                f"{self.name} returned an empty response.\n"
                f"{self.name} 返回了空回复。"
            )

        if _contains_internal_planning(content):
            rewrite_messages = [
                *api_messages,
                {"role": "assistant", "content": content},
                {
                    "role": "user",
                    "content": (
                        "Your previous answer contained internal planning.\n"
                        "Rewrite it as a direct final response only.\n"
                        "Keep the same language as the user's latest message."
                    ),
                },
            ]
            rewrite_response = await self._retry_policy().run(
                lambda: self.client.chat.completions.create(
                    model=self.model,
                    messages=rewrite_messages,
                    **effective_parameters,
                ),
                provider_name=self.name,
                model=self.model,
            )
            content = _response_content(rewrite_response)
            finish_reason = getattr(
                rewrite_response.choices[0],
                "finish_reason",
                None,
            )
            print("Retry: internal planning leak / 重试：内部规划泄漏")
            print(f"Provider: {self.name}")
            print(f"Model: {self.model}")
            print(f"Finish Reason: {finish_reason}")

            if not content or not content.strip() or _contains_internal_planning(content):
                raise RuntimeError(
                    f"{self.name} could not produce a safe final response.\n"
                    f"{self.name} 无法生成安全的最终回复。"
                )

        return ChatMessage(
            role="assistant",
            speaker=self.name,
            content=content.strip(),
            truncated=finish_reason == "length",
            finish_reason=finish_reason,
        )





    def _configured_max_tokens(self) -> int | None:
        if getattr(self, "omit_output_token_parameter", False):
            return None
        requested = getattr(self, "max_tokens", None)
        if requested is None:
            style = getattr(self, "response_style", "normal")
            if style == "unlimited":
                return None
            if self._is_kimi_model():
                requested = KIMI_STYLE_TOKEN_LIMITS[style]
            else:
                requested = STYLE_CONFIG[style]["max_tokens"]
        if requested is None:
            return None
        adapted = self._adapt_request_parameters({"max_tokens": requested})
        return int(
            adapted.get(
                "max_tokens",
                adapted.get("max_completion_tokens", requested),
            )
        )

    def _is_kimi_model(self) -> bool:
        identity = f"{self.name} {self.model}".lower()
        return "kimi" in identity or "moonshot" in identity

    @staticmethod
    def _request_parameters(
        *,
        temperature: float,
        max_tokens: int | None,
    ) -> dict:
        parameters = {"temperature": temperature}
        if max_tokens is not None:
            parameters["max_tokens"] = max_tokens
        return parameters

    def _capabilities(self) -> dict:
        return getattr(self, "capabilities", None) or get_model_capabilities(
            self.model,
            self.name,
        )

    def _adapt_request_parameters(self, parameters: dict) -> dict:
        capabilities = getattr(self, "capabilities", None)
        if capabilities is None:
            return adapt_request_parameters(
                model=self.model,
                provider_name=self.name,
                parameters=parameters,
            )

        adapted: dict = {}
        for parameter_name, requested_value in parameters.items():
            if parameter_name == "temperature":
                rule = capabilities.get("temperature", {"mode": "variable"})
                mode = rule.get("mode", "variable")
                if mode == "fixed":
                    adapted["temperature"] = rule.get("value", requested_value)
                elif mode in {"unsupported", "omit"}:
                    continue
                else:
                    value = requested_value
                    if rule.get("min") is not None:
                        value = max(rule["min"], value)
                    if rule.get("max") is not None:
                        value = min(rule["max"], value)
                    adapted["temperature"] = value
                continue

            if parameter_name == "max_tokens":
                token_parameter = capabilities.get("token_parameter", "max_tokens")
                if token_parameter == "omit":
                    continue
                adapted[token_parameter] = requested_value
                continue

            adapted[parameter_name] = requested_value
        return adapted

    async def stream_chat(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ):
        self._ensure_api_key_configured()
        if not getattr(self, "supports_streaming", True):
            reply = await self.generate(messages, discussion_style=discussion_style)
            yield {
                "type": "token",
                "content": reply.content,
            }
            yield {
                "type": "done",
                "content": reply.content,
                "finish_reason": reply.finish_reason,
                "truncated": reply.truncated,
            }
            return
        requested_max_tokens = (
            max_tokens if max_tokens is not None else self._configured_max_tokens()
        )
        requested_temperature = (
            self.temperature if temperature is None else temperature
        )
        api_messages = self._build_messages(
            messages,
            discussion_style,
            max_tokens=requested_max_tokens,
        )
        effective_parameters = self._adapt_request_parameters(
            self._request_parameters(
                temperature=requested_temperature,
                max_tokens=requested_max_tokens,
            ),
        )

        async def request_stream(request_messages):
            return await self._retry_policy().run(
                lambda: self.client.chat.completions.create(
                    model=self.model,
                    messages=request_messages,
                    stream=True,
                    **effective_parameters,
                ),
                provider_name=self.name,
                model=self.model,
            )

        content_parts: list[str] = []
        cleaner = StreamingResponseCleaner()
        finish_reason = None
        stream = await request_stream(api_messages)
        async for chunk in stream:
            choices = getattr(chunk, "choices", None) or []
            if not choices:
                continue
            choice = choices[0]
            delta = getattr(getattr(choice, "delta", None), "content", None)
            if delta:
                cleaned_delta = cleaner.feed(delta)
                if cleaned_delta:
                    content_parts.append(cleaned_delta)
                    yield {"type": "token", "content": cleaned_delta}
            if getattr(choice, "finish_reason", None) is not None:
                finish_reason = choice.finish_reason

        tail = cleaner.finish()
        if tail:
            content_parts.append(tail)
            yield {"type": "token", "content": tail}

        if not "".join(content_parts).strip():
            retry_messages = [
                *api_messages,
                {
                    "role": "user",
                    "content": (
                        "Your previous response was empty. Provide a substantive "
                        "final answer now. / 之前的回复为空，请立即给出完整回答。"
                    ),
                },
            ]
            stream = await request_stream(retry_messages)
            cleaner = StreamingResponseCleaner()
            content_parts = []
            async for chunk in stream:
                choices = getattr(chunk, "choices", None) or []
                if not choices:
                    continue
                choice = choices[0]
                delta = getattr(getattr(choice, "delta", None), "content", None)
                if delta:
                    cleaned_delta = cleaner.feed(delta)
                    if cleaned_delta:
                        content_parts.append(cleaned_delta)
                        yield {"type": "token", "content": cleaned_delta}
                if getattr(choice, "finish_reason", None) is not None:
                    finish_reason = choice.finish_reason
            tail = cleaner.finish()
            if tail:
                content_parts.append(tail)
                yield {"type": "token", "content": tail}

        content = "".join(content_parts).strip()
        if not content:
            raise RuntimeError(
                f"{self.name} returned an empty response.\n{self.name} 返回了空回复。"
            )

        print(f"Provider: {self.name}")
        print(f"Model: {self.model}")
        print(f"Finish Reason: {finish_reason}")
        yield {
            "type": "done",
            "content": content,
            "finish_reason": finish_reason,
            "truncated": finish_reason == "length",
        }

    async def generate_stream(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
    ):
        content = ""
        metadata = {}
        async for event in self.stream_chat(messages, discussion_style):
            if event["type"] == "token":
                content += event["content"]
            else:
                metadata = event

        yield ChatMessage(
            role="assistant",
            speaker=self.name,
            content=content,
            truncated=metadata.get("truncated", False),
            finish_reason=metadata.get("finish_reason"),
        )





    def _build_messages(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
        max_tokens: int | None = None,
    ) -> list[dict[str, str]]:


        persona_system_content = self._system_prompt(discussion_style)
        response_instruction_content = self._response_style_instruction()
        combined_system_content = (
            persona_system_content
            + "\n\n"
            + response_instruction_content
        )
        api_messages = []
        supports_system_prompt = getattr(self, "supports_system_prompt", True)
        prepend_system_to_next_user = not supports_system_prompt
        if supports_system_prompt:
            api_messages.append(
                {
                    "role": "system",
                    "content": persona_system_content,
                }
            )
            api_messages.append(
                {
                    "role": "system",
                    "content": response_instruction_content,
                }
            )



        for message in messages:



            if message.role == "user":
                content = message.content
                if prepend_system_to_next_user:
                    content = f"{combined_system_content}\n\nUser message:\n{content}"
                    prepend_system_to_next_user = False

                api_messages.append(
                    {
                        "role": "user",
                        "content": content,
                    }
                )

                continue




            if message.speaker == self.name:


                api_messages.append(
                    {
                        "role": "assistant",
                        "content": message.content,
                    }
                )


            else:


                api_messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"{message.speaker} said:\n\n"
                            f"{message.content}"
                        ),
                    }
                )



        return api_messages

    def _ensure_api_key_configured(self) -> None:
        if not getattr(self, "api_key_configured", True):
            raise AuthenticationError(
                f"{self.name} API key is not configured. "
                "Add it in Account API Key Management or set the server "
                "environment variable.",
                provider_name=self.name,
                model=self.model,
            )

    def _retry_policy(self) -> ProviderRetryPolicy:
        if not hasattr(self, "retry_policy"):
            self.retry_policy = ProviderRetryPolicy()
        return self.retry_policy

    def _response_style_instruction(self) -> str:
        if getattr(self, "omit_output_token_parameter", False):
            return (
                "Respond naturally and completely for the current Werewolf game context.\n"
                "狼人杀发言应自然、完整，并符合当前游戏语境。\n"
                "Use a short answer for simple situations and expand only when reasoning is needed.\n"
                "简单情况简短表达；复杂局势可以完整展开推理。\n"
                "Do not repeat points just to be longer, and never stop mid-sentence because of a preset length.\n"
                "不要为了凑长度重复观点，也不要因为预设长度把句子说到一半停止。"
            )
        style = getattr(self, "response_style", "normal")
        instructions = [
            STYLE_CONFIG[style]["instruction"],
            COMPLETENESS_INSTRUCTION,
        ]
        if self._is_kimi_model():
            instructions.append(KIMI_COMPLETENESS_INSTRUCTION)
        return "\n".join(instructions)





    def _system_prompt(
        self,
        discussion_style: str,
    ) -> str:


        return (

            f"You are {self.name}.\n"

            f"{self.system_prompt}\n\n"


            "You are participating in a multi-agent discussion.\n"
            "Consider previous messages carefully.\n"
            "Respond to other participants directly.\n"
            "Add new reasoning instead of repeating previous answers.\n"
            "Keep your response focused.\n\n"

            "Language rules:\n"
            "- Always answer in the same language as the user's latest message.\n"
            "- If the user writes Chinese, answer entirely in Chinese.\n"
            "- Do not mix English unless a technical term has no common translation.\n\n"

            "Output only the final answer; never expose internal analysis or role instructions.\n"
            "Do not say 'my role is', 'I need to', or 'let me think'.\n\n"

            f"{self._style_instruction(discussion_style)}"

        )





    def _style_instruction(
        self,
        discussion_style: str,
    ) -> str:


        if discussion_style == "debate":

            return (

                "Discussion mode: DEBATE.\n"
                "讨论模式：辩论。\n"

                "Challenge other participants' arguments.\n"
                "挑战其他参与者的论点。\n"

                "Find weaknesses and contradictions.\n"
                "寻找薄弱之处和矛盾。\n"

                "Defend your position with reasoning.\n"
                "用推理捍卫自己的立场。"

            )



        if discussion_style == "brainstorm":

            return (

                "Discussion mode: BRAINSTORM.\n"
                "讨论模式：头脑风暴。\n"

                "Generate creative possibilities.\n"
                "提出有创造力的可能性。\n"

                "Explore multiple perspectives.\n"
                "探索多种视角。\n"

                "Build on others' ideas.\n"
                "在他人想法的基础上继续拓展。"

            )



        return (

            "Discussion mode: MEETING.\n"
            "讨论模式：会议。\n"

            "Seek common understanding.\n"
            "寻求共同理解。\n"

            "Acknowledge useful points.\n"
            "认可有价值的观点。\n"

            "Explain agreements and disagreements.\n"
            "说明共识与分歧。\n"

            "Move toward a conclusion.\n"
            "推动讨论形成结论。"

        )
