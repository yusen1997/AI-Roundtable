import logging
from collections.abc import AsyncIterator

from app.database.session_memory import get_messages, save_message
from app.models.chat import ChatMessage, ParticipantConfig
from app.models.session import Session, SessionMessage
from app.providers.factory import create_provider
from app.providers.errors import provider_model, summarize_provider_error
from app.utils.mention import parse_mentions


logger = logging.getLogger(__name__)


class ChatRoomOrchestrator:
    """Coordinates one sequential group-chat response from every participant."""

    def __init__(
        self,
        session: Session,
        participants: list[ParticipantConfig],
        user_id: int | None = None,
    ) -> None:
        if not participants:
            raise ValueError(
                "At least one AI participant is required.\n"
                "至少需要一个AI参与者。"
            )

        self.session = session
        self.participants = participants
        self.user_id = user_id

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
            if event["type"] == "done":
                generated_messages.append(event["message"])
        return generated_messages

    async def run_events(
        self,
        user_message: str,
    ) -> AsyncIterator[dict]:
        logger.warning("[CHATROOM] orchestrator started")
        logger.warning("[CHATROOM] message_length=%s", len(user_message))
        mention_result = parse_mentions(
            user_message,
            extra_mentions=self._participant_mentions(),
        )
        mentions = mention_result["mentions"]
        clean_text = mention_result["clean_text"] or user_message.strip()
        logger.warning("[CHATROOM] mentions parsed: %s", mentions)
        logger.warning("[CHATROOM] clean_text_length=%s", len(clean_text))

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
        logger.warning("[CHATROOM] user message saved")

        selected_participants = self.participants
        if mentions and "all" not in mentions:
            selected_participants = [
                participant
                for participant in self.participants
                if participant.model.lower() in mentions
            ]

        logger.warning(
            "[CHATROOM] target participants: %s",
            [participant.model for participant in selected_participants],
        )
        if mentions and "all" not in mentions and not selected_participants:
            logger.warning(
                "[CHATROOM] no participants matched mentions=%s available=%s",
                mentions,
                [participant.model for participant in self.participants],
            )

        for participant in selected_participants:
            logger.warning("[CHATROOM] resolving participant: %s", participant.model)
            logger.warning("[CHATROOM] scheduling AI reply: %s", participant.model)
            logger.warning("[CHATROOM] AI task started: %s", participant.model)
            try:
                logger.warning("[CHATROOM] creating provider: %s", participant.model)
                if self.user_id is None:
                    provider = create_provider(participant)
                else:
                    provider = create_provider(participant, user_id=self.user_id)
                logger.warning(
                    "[CHATROOM] provider config found: %s -> %s",
                    participant.model,
                    provider.name,
                )
                yield {
                    "type": "status",
                    "speaker": provider.name,
                    "status": "thinking",
                }
                logger.warning("[CHATROOM] status event yielded: %s", provider.name)
            except Exception as error:
                error_info = summarize_provider_error(
                    provider_name=participant.model,
                    model=participant.model,
                    error=error,
                )
                logger.exception(
                    "[CHATROOM] provider creation failed: %s",
                    participant.model,
                )
                yield {
                    "type": "error",
                    "speaker": participant.model,
                    "message": error_info.message,
                    "error_type": error_info.error_type,
                    "error_detail": error_info.detail,
                }
                continue

            content_parts: list[str] = []
            metadata: dict = {}
            try:
                logger.warning("[CHATROOM] calling provider: %s", participant.model)
                async for event in provider.stream_chat(
                    self._session_history(get_messages(self.session.id)),
                    discussion_style="meeting",
                ):
                    if event["type"] == "token":
                        content_parts.append(event["content"])
                        logger.warning(
                            "[CHATROOM] provider token received: %s length=%s",
                            provider.name,
                            len(event["content"]),
                        )
                        yield {
                            "type": "token",
                            "speaker": provider.name,
                            "content": event["content"],
                        }
                    elif event["type"] == "done":
                        metadata = event
                        logger.warning(
                            "[CHATROOM] provider returned: %s finish_reason=%s",
                            provider.name,
                            event.get("finish_reason"),
                        )

                content = "".join(content_parts).strip()
                logger.warning(
                    "[CHATROOM] response length: %s speaker=%s",
                    len(content),
                    provider.name,
                )
                if not content:
                    raise RuntimeError(
                        f"{provider.name} returned an empty response."
                    )

                saved_reply = save_message(
                    SessionMessage(
                        session_id=self.session.id,
                        speaker=provider.name,
                        role="assistant",
                        content=content,
                        round_number=None,
                        message_type="chat",
                        truncated=metadata.get("truncated", False),
                    )
                )
                logger.warning("[CHATROOM] AI message created: %s", provider.name)
                logger.warning("[CHATROOM] event appended: AI_MESSAGE speaker=%s", provider.name)
                yield {
                    "type": "done",
                    "speaker": provider.name,
                    "message": saved_reply,
                    "truncated": saved_reply.truncated,
                }
            except Exception as error:
                error_info = summarize_provider_error(
                    provider_name=provider.name,
                    model=provider_model(provider),
                    error=error,
                )
                logger.exception(
                    "[CHATROOM] AI reply failed: %s",
                    provider.name,
                )
                yield {
                    "type": "error",
                    "speaker": provider.name,
                    "message": error_info.message,
                    "error_type": error_info.error_type,
                    "error_detail": error_info.detail,
                }

    def _participant_mentions(self) -> dict[str, str]:
        aliases: dict[str, str] = {}
        for participant in self.participants:
            model_id = participant.model.lower()
            aliases[model_id] = model_id
            aliases[model_id.replace(":", "")] = model_id
            aliases[model_id.replace(":", "-")] = model_id
        return aliases
