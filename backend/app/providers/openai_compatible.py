from openai import AsyncOpenAI
import time

from app.models.chat import ChatMessage
from app.providers.base import AIProvider
from app.providers.capabilities import adapt_request_parameters


MAX_OUTPUT_TOKENS = 2500
TOKEN_LIMITS = {
    "short": 500,
    "normal": 1500,
    "detailed": 2500,
}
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

    message = response.choices[0].message
    return getattr(message, "content", None)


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
    ) -> None:


        self.name = name
        self.system_prompt = system_prompt

        self.model = model

        self.temperature = temperature



        self.client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
        )




    async def generate(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
    ) -> ChatMessage:


        response_length = getattr(self, "response_length", "normal")
        max_tokens = TOKEN_LIMITS.get(response_length, TOKEN_LIMITS["normal"])
        api_messages = self._build_messages(
            messages,
            discussion_style,
            max_tokens=max_tokens,
        )

        effective_parameters = adapt_request_parameters(
            model=self.model,
            provider_name=self.name,
            parameters={
                "temperature": self.temperature,
                "max_tokens": max_tokens,
            },
        )
        effective_temperature = effective_parameters.get(
            "temperature"
        )


        start_time = time.perf_counter()



        response = (
            await self.client.chat.completions.create(
                model=self.model,
                messages=api_messages,
                **effective_parameters,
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
                await self.client.chat.completions.create(
                    model=self.model,
                    messages=retry_messages,
                    **effective_parameters,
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
            rewrite_response = await self.client.chat.completions.create(
                model=self.model,
                messages=rewrite_messages,
                **effective_parameters,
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

        if finish_reason == "length":
            content = (
                f"{content.rstrip()}\n\n"
                "[Response truncated because maximum length reached]\n"
                "[回复因达到最大长度而被截断]"
            )



        return ChatMessage(
            role="assistant",
            speaker=self.name,
            content=content.strip(),
        )





    async def generate_stream(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
    ):

        """
        Temporary streaming fallback.

        Real token streaming will be implemented later.
        """

        response = await self.generate(
            messages,
            discussion_style,
        )


        yield response





    def _build_messages(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
        max_tokens: int | None = None,
    ) -> list[dict[str, str]]:


        api_messages = [
            {
                "role": "system",
                "content": self._system_prompt(
                    discussion_style,
                ),
            }
        ]

        if max_tokens is None:
            response_length = getattr(self, "response_length", "normal")
            max_tokens = TOKEN_LIMITS.get(
                response_length,
                TOKEN_LIMITS["normal"],
            )
        api_messages.append({
            "role": "system",
            "content": self._response_budget_instruction(max_tokens),
        })



        for message in messages:



            if message.role == "user":

                api_messages.append(
                    {
                        "role": "user",
                        "content": message.content,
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

    @staticmethod
    def _response_budget_instruction(max_tokens: int) -> str:
        if max_tokens <= 500:
            return (
                f"You have a strict response budget of {max_tokens} tokens.\n"
                "Before answering:\n"
                "- Identify your main conclusion.\n"
                "- Select only the strongest arguments.\n"
                "- Avoid unnecessary background explanation.\n"
                "- Express your complete viewpoint before reaching the limit.\n"
                "Prioritize completeness over length."
            )
        if max_tokens <= 1500:
            return (
                f"You have a response budget of {max_tokens} tokens.\n"
                "Provide a complete but focused analysis.\n"
                "Structure:\n"
                "- Main conclusion\n"
                "- Key reasoning\n"
                "- Important counterpoints\n"
                "Avoid repeating previous discussion."
            )
        return (
            f"You have a response budget of {max_tokens} tokens.\n"
            "Provide a detailed analysis.\n"
            "Include:\n"
            "- Main position\n"
            "- Supporting reasoning\n"
            "- Counterarguments when useful\n"
            "- Final conclusion\n"
            "Avoid unnecessary introductions."
        )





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
