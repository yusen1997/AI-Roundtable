from collections.abc import AsyncIterator

from app.database.session_memory import get_messages, save_message
from app.models.chat import ChatMessage, ParticipantConfig
from app.models.session import Session, SessionMessage
from app.providers.factory import create_provider
from app.utils.mention import parse_mentions


class ChatRoomOrchestrator:
    """Coordinates one sequential group-chat response from every participant."""

    def __init__(
        self,
        session: Session,
        participants: list[ParticipantConfig],
    ) -> None:
        if not participants:
            raise ValueError(
                "At least one AI participant is required.\n"
                "至少需要一个AI参与者。"
            )

        self.session = session
        self.participants = participants

    @staticmethod
    def _session_history(
        messages: list[SessionMessage],
    ) -> list[ChatMessage]:
        """Preserve semantic history and let each provider format identities.

        OpenAICompatibleProvider._build_messages is the shared identity-aware
        formatter: a provider's own turns become assistant messages and other
        agents' turns become attributed user messages.
        """
        return [
            ChatMessage(
                role=(
                    "user"
                    if message.role == "user"
                    else "assistant"
                ),
                speaker=message.speaker,
                content=message.content,
                round_number=message.round_number,
            )
            for message in messages
        ]

    async def run(
        self,
        user_message: str,
    ) -> list[SessionMessage]:
        generated_messages: list[SessionMessage] = []
        async for event in self.run_events(user_message):
            if event["type"] == "message":
                generated_messages.append(event["message"])
        return generated_messages

    async def run_events(
        self,
        user_message: str,
    ) -> AsyncIterator[dict]:
        mention_result = parse_mentions(user_message)
        mentions = mention_result["mentions"]
        clean_text = mention_result["clean_text"] or user_message.strip()
        save_message(
            SessionMessage(
                session_id=self.session.id,
                speaker="user",
                role="user",
                content=clean_text,
                round_number=None,
                mentions=mentions or None,
                message_type="chat",
            )
        )

        selected_participants = self.participants
        if mentions and "all" not in mentions:
            selected_participants = [
                participant
                for participant in self.participants
                if participant.model.lower() in mentions
            ]

        for participant in selected_participants:
            provider = create_provider(participant)
            yield {
                "type": "status",
                "speaker": provider.name,
                "status": "thinking",
            }
            reply = await provider.generate(
                self._session_history(
                    get_messages(self.session.id)
                ),
                discussion_style="meeting",
            )
            saved_reply = save_message(
                SessionMessage(
                    session_id=self.session.id,
                    speaker=provider.name,
                    role="assistant",
                    content=reply.content,
                    round_number=None,
                    message_type="chat",
                )
            )
            yield {
                "type": "message",
                "speaker": provider.name,
                "message": saved_reply,
            }
