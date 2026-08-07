import asyncio

from app.models.chat import (
    ChatMessage,
    RoundtableTurn,
)

from app.providers.base import AIProvider
from app.models.session import Session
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
                    ),
                    turn=turn,
                    round_number=round_number,
                )
                if turn.message is not None:
                    self.session.summary = turn.message.content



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



                yield {
                    "type": "turn",
                    "turn": turn,
                }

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
                await self._execute_turn(
                    provider=moderator,
                    messages=build_context(
                        self.session,
                        current_round_messages,
                        original_topic=topic,
                    ),
                    turn=turn,
                    round_number=round_number,
                )
                if turn.message is not None:
                    self.session.summary = turn.message.content
                yield {"type": "turn", "turn": turn}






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

                    turn.error = str(error)


                    return
