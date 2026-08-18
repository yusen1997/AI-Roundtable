import uuid
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


ConversationMessageType = Literal[
    "SYSTEM",
    "PUBLIC_MESSAGE",
    "PLAYER_SPEECH",
    "SHERIFF_SPEECH",
    "ANNOUNCEMENT",
    "SYSTEM_ANNOUNCEMENT",
    "GOD_MESSAGE",
    "VOTE_RESULT",
    "LAST_WORD",
    "GAME_RESULT",
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class WerewolfConversationMessage(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    simulation_id: str
    message_type: ConversationMessageType
    speaker: str = "System"
    seat_number: int | None = Field(default=None, ge=1)
    content: str = Field(min_length=1)
    timestamp: datetime = Field(default_factory=utc_now)


class WerewolfConversationService:
    """Public lobby conversation scoped to one Werewolf engine."""

    def __init__(self, engine) -> None:
        self.engine = engine
        if not hasattr(engine, "conversation_messages"):
            engine.conversation_messages = []

    def list_messages(self) -> list[WerewolfConversationMessage]:
        return list(self.engine.conversation_messages)

    def add_message(
        self,
        *,
        message_type: ConversationMessageType,
        content: str,
        speaker: str = "System",
        seat_number: int | None = None,
    ) -> WerewolfConversationMessage:
        message = WerewolfConversationMessage(
            simulation_id=self.engine.simulation.id,
            message_type=message_type,
            speaker=speaker,
            seat_number=seat_number,
            content=content,
        )
        self.engine.conversation_messages.append(message)
        event = self.engine.record_event(message_type, {
            "message_id": message.id,
            "speaker": speaker,
            "seat_number": seat_number,
            "content": content,
        })
        if message_type != "SYSTEM":
            self.engine.memory_store.sync_public_events(self.engine)
            entry = f"{speaker}: {content}"
            for seat in getattr(self.engine, "seats", []):
                memory = self.engine.memory_store.get_or_create(seat.seat_number)
                if entry not in memory.public_messages:
                    memory.public_messages.append(entry)
        return message

    def system(self, content: str) -> WerewolfConversationMessage:
        return self.add_message(message_type="SYSTEM", content=content)

    def announcement(self, content: str) -> WerewolfConversationMessage:
        return self.add_message(message_type="ANNOUNCEMENT", content=content)

    def god_message(self, content: str) -> WerewolfConversationMessage:
        return self.add_message(
            message_type="GOD_MESSAGE",
            speaker="God",
            content=content,
        )

    def vote_result(self, content: str) -> WerewolfConversationMessage:
        return self.add_message(
            message_type="VOTE_RESULT",
            speaker="System",
            content=content,
        )

    def last_word(
        self,
        *,
        seat_number: int,
        content: str,
    ) -> WerewolfConversationMessage:
        return self.add_message(
            message_type="LAST_WORD",
            speaker=f"Seat {seat_number}",
            seat_number=seat_number,
            content=content,
        )

    def player_speech(
        self,
        *,
        seat_number: int,
        content: str,
    ) -> WerewolfConversationMessage:
        return self.add_message(
            message_type="PLAYER_SPEECH",
            speaker=f"Seat {seat_number}",
            seat_number=seat_number,
            content=content,
        )
