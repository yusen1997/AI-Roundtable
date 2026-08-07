from app.models.chat import ChatMessage
from app.providers.base import AIProvider


class ModeratorProvider(AIProvider):
    """You are the moderator of an AI discussion.

Your task is NOT to repeat participants' answers.

Instead:
1. Identify points where participants agree.
2. Identify major disagreements.
3. Compare the strongest arguments.
4. Extract useful insights from both sides.
5. Provide a concise final conclusion.

Structure your response clearly.
Do not copy large parts of previous messages."""

    def __init__(self) -> None:
        self.name = "moderator"
        self.role = "discussion moderator"

    async def generate(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
    ) -> ChatMessage:

        participants = [
            message.content
            for message in messages
            if message.role == "assistant"
        ]

        summary = (
            "Discussion summary:\n"
            + "\n".join(participants[-2:])
        )

        return ChatMessage(
            role="assistant",
            speaker=self.name,
            content=summary,
        )
