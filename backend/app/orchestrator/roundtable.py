import asyncio

from app.models.chat import (
    ChatMessage,
    RoundtableTurn,
)

from app.providers.base import AIProvider
from app.providers.errors import provider_model, summarize_provider_error
from app.models.session import RoundSummary, Session
from app.services.context_builder import build_context



class RoundtableOrchestrator:
    """
    Coordinates AI participants using sequential turn execution.
    """


    def __init__(
        self,
        providers: list[AIProvider],
        discussion_style: str = "meeting",
        turn_timeout_seconds: float = 30.0,
        max_retries: int = 1,
        moderator_provider: AIProvider | None = None,
        session: Session | None = None,
    ) -> None:


        if not providers and moderator_provider is None:
            raise ValueError(
                "At least one AI provider is required.\n"
                "至少需要一个AI参与者。"
            )


        if turn_timeout_seconds <= 0:
            raise ValueError(
                "Turn timeout must be greater than zero.\n"
                "单次发言超时时间必须大于零。"
            )


        if max_retries < 0:
            raise ValueError(
                "Maximum retries cannot be negative.\n"
                "最大重试次数不能为负数。"
            )


        self.providers = providers
        self.moderator_provider = moderator_provider
        self.session = session

        self.discussion_style = (
            discussion_style
        )

        self.turn_timeout_seconds = (
            turn_timeout_seconds
        )

        self.max_retries = max_retries



    def _initial_message(
        self,
        topic: str,
    ) -> ChatMessage:

        return ChatMessage(
            role="user",
            speaker="user",
            content=(
                f"Discussion style: "
                f"{self.discussion_style}\n"
                f"讨论模式：{self.discussion_style}\n\n"
                f"Topic / 主题：\n{topic}"
            ),
            round_number=0,
        )



    async def run(
        self,
        topic: str,
        rounds: int,
    ) -> list[RoundtableTurn]:


        messages = [
            self._initial_message(topic)
        ]


        turns: list[RoundtableTurn] = []

        if self.session is None:
            self.session = Session(
                id="runtime-roundtable",
                mode="structured",
                title=topic[:200],
            )



        for round_number in range(
            1,
            rounds + 1,
        ):


            current_round_messages: list[ChatMessage] = []

            for provider in self.providers:


                turn = RoundtableTurn(
                    round_number=round_number,
                    speaker=provider.name,
                    status="pending",
                )


                turns.append(turn)



                await self._execute_turn(
                    provider=provider,
                    messages=(
                        build_context(
                            self.session,
                            current_round_messages,
                            original_topic=topic,
                        )
                        if self.moderator_provider else messages
                    ),
                    turn=turn,
                    round_number=round_number,
                )

                if turn.message is not None and self.moderator_provider:
                    current_round_messages.append(turn.message)
                    messages.append(turn.message)

            if self.moderator_provider is not None:
                moderator = self.moderator_provider
                turn = RoundtableTurn(
                    round_number=round_number,
                    speaker=moderator.name,
                    status="pending",
                )
                turns.append(turn)
                await self._execute_turn(
                    provider=moderator,
                    messages=build_context(
                        self.session,
                        current_round_messages,
                        original_topic=topic,
                        include_previous_summary=False,
                    ),
                    turn=turn,
                    round_number=round_number,
                )
                if turn.message is not None:
                    self._record_round_summary(round_number, turn.message.content)



        return turns





    async def stream(
        self,
        topic: str,
        rounds: int,
    ):


        messages = [
            self._initial_message(topic)
        ]

        if self.session is None:
            self.session = Session(
                id="runtime-roundtable",
                mode="structured",
                title=topic[:200],
            )



        for round_number in range(
            1,
            rounds + 1,
        ):


            current_round_messages: list[ChatMessage] = []

            for provider in self.providers:


                turn = RoundtableTurn(
                    round_number=round_number,
                    speaker=provider.name,
                    status="pending",
                )



                yield {
                    "type": "status",
                    "round_number": round_number,
                    "speaker": provider.name,
                    "status": "generating",
                }



                turn_messages = (
                        build_context(
                            self.session,
                            current_round_messages,
                            original_topic=topic,
                        )
                        if self.moderator_provider else messages
                )
                async for event in self._stream_turn(
                    provider=provider,
                    messages=turn_messages,
                    turn=turn,
                    round_number=round_number,
                ):
                    yield event

                if turn.message is not None and self.moderator_provider:
                    current_round_messages.append(turn.message)
                    messages.append(turn.message)

            if self.moderator_provider is not None:
                moderator = self.moderator_provider
                turn = RoundtableTurn(
                    round_number=round_number,
                    speaker=moderator.name,
                    status="pending",
                )
                yield {
                    "type": "status",
                    "round_number": round_number,
                    "speaker": moderator.name,
                    "status": "generating",
                }
                moderator_messages = build_context(
                        self.session,
                        current_round_messages,
                        original_topic=topic,
                        include_previous_summary=False,
                )
                async for event in self._stream_turn(
                    provider=moderator,
                    messages=moderator_messages,
                    turn=turn,
                    round_number=round_number,
                ):
                    if event["type"] == "done" and turn.message is not None:
                        yield {
                            "type": "summary",
                            "round": round_number,
                            "round_number": round_number,
                            "speaker": moderator.name,
                            "content": turn.message.content,
                            "turn": turn,
                        }
                    else:
                        yield event
                if turn.message is not None:
                    self._record_round_summary(round_number, turn.message.content)

    def _record_round_summary(self, round_number: int, content: str) -> None:
        summary = RoundSummary(round_number=round_number, content=content)
        self.session.summary = content
        self.session.round_summaries = [
            existing
            for existing in self.session.round_summaries
            if existing.round_number != round_number
        ]
        self.session.round_summaries.append(summary)
        self.session.round_summaries.sort(key=lambda item: item.round_number)

    async def _stream_turn(
        self,
        provider: AIProvider,
        messages: list[ChatMessage],
        turn: RoundtableTurn,
        round_number: int,
    ):
        turn.status = "generating"
        content_parts: list[str] = []
        metadata: dict = {}
        try:
            async with asyncio.timeout(self.turn_timeout_seconds):
                async for event in provider.stream_chat(
                    messages,
                    discussion_style=self.discussion_style,
                ):
                    if event["type"] == "token":
                        content_parts.append(event["content"])
                        yield {
                            "type": "token",
                            "round_number": round_number,
                            "speaker": provider.name,
                            "content": event["content"],
                        }
                    elif event["type"] == "done":
                        metadata = event

            content = "".join(content_parts).strip()
            if not content:
                raise RuntimeError(
                    f"{provider.name} returned an empty response.\n"
                    f"{provider.name} 返回了空回复。"
                )
            reply = ChatMessage(
                role="assistant",
                speaker=provider.name,
                content=content,
                round_number=round_number,
                truncated=metadata.get("truncated", False),
                finish_reason=metadata.get("finish_reason"),
            )
            turn.message = reply
            turn.status = "completed"
            turn.truncated = reply.truncated
            messages.append(reply)
            yield {"type": "done", "speaker": provider.name, "turn": turn}
        except TimeoutError:
            turn.status = "timed_out"
            turn.error = (
                f"{provider.name} exceeded the {self.turn_timeout_seconds}-second timeout.\n"
                f"{provider.name} 超过了{self.turn_timeout_seconds}秒的响应时限。"
            )
            yield {
                "type": "error",
                "speaker": provider.name,
                "message": turn.error,
                "turn": turn,
            }
        except Exception as error:
            turn.status = "failed"
            error_info = summarize_provider_error(
                provider_name=provider.name,
                model=provider_model(provider),
                error=error,
            )
            turn.error = error_info.message
            turn.error_type = error_info.error_type
            turn.error_detail = error_info.detail
            yield {
                "type": "error",
                "speaker": provider.name,
                "message": turn.error,
                "error_type": turn.error_type,
                "error_detail": turn.error_detail,
                "turn": turn,
            }






    async def _execute_turn(
        self,
        provider: AIProvider,
        messages: list[ChatMessage],
        turn: RoundtableTurn,
        round_number: int,
    ) -> None:



        turn.status = "generating"



        for attempt in range(
            self.max_retries + 1,
        ):


            try:


                reply = await asyncio.wait_for(
                    provider.generate(
                        messages,
                        discussion_style=(
                            self.discussion_style
                        ),
                    ),
                    timeout=(
                        self.turn_timeout_seconds
                    ),
                )



                reply.round_number = (
                    round_number
                )


                turn.message = reply

                turn.status = "completed"
                turn.truncated = reply.truncated



                messages.append(reply)



                return



            except TimeoutError:


                if attempt == self.max_retries:


                    turn.status = "timed_out"


                    turn.error = (
                        f"{provider.name} exceeded "
                        f"the "
                        f"{self.turn_timeout_seconds}"
                        f"-second timeout.\n"
                        f"{provider.name} 超过了"
                        f"{self.turn_timeout_seconds}秒的响应时限。"
                    )


                    return




            except Exception as error:


                if attempt == self.max_retries:


                    turn.status = "failed"

                    error_info = summarize_provider_error(
                        provider_name=provider.name,
                        model=provider_model(provider),
                        error=error,
                    )
                    turn.error = error_info.message
                    turn.error_type = error_info.error_type
                    turn.error_detail = error_info.detail


                    return
