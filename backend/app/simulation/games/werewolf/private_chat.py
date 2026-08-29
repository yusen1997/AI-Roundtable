import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from app.simulation.models import SimulationEvent


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class WerewolfPrivateChatMessage(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    simulation_id: str
    chat_id: str
    channel_id: str | None = None
    request_id: str | None = None
    trigger_message_id: str | None = None
    speaker: str
    speaker_seat: int | None = None
    content: str
    source: str = "human"
    created_at: datetime = Field(default_factory=utc_now)


class WerewolfPrivateChat(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    simulation_id: str
    participants: list[int] = Field(default_factory=list)
    chat_type: str = "custom"
    messages: list[WerewolfPrivateChatMessage] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class WerewolfPrivateChatService:
    """In-memory private chat service scoped to one Werewolf engine instance."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine
        if not hasattr(self.engine, "private_chats"):
            self.engine.private_chats = {}

    def create_chat(
        self,
        *,
        participants: list[int],
        chat_type: str = "custom",
    ) -> WerewolfPrivateChat:
        normalized_participants = sorted(set(participants))
        if not normalized_participants:
            raise ValueError("At least one participant is required.")

        chat = WerewolfPrivateChat(
            simulation_id=self.engine.simulation.id,
            participants=normalized_participants,
            chat_type=chat_type,
        )
        self.engine.private_chats[chat.id] = chat
        self._record("PRIVATE_CHAT_CREATED", {
            "chat_id": chat.id,
            "participants": normalized_participants,
            "chat_type": chat_type,
        })
        return chat

    def create_wolf_chat(self) -> WerewolfPrivateChat:
        wolf_seats = [
            seat_number
            for seat_number, role_id in self.engine.game_state.roles.items()
            if role_id == "werewolf"
        ]
        return self.create_chat(participants=wolf_seats, chat_type="wolf")

    def get_chat(
        self,
        chat_id: str,
        *,
        requester_seat: int | None = None,
        god: bool = False,
    ) -> WerewolfPrivateChat:
        chat = self._find_chat(chat_id)
        self._assert_can_access(chat, requester_seat=requester_seat, god=god)
        return chat

    def add_message(
        self,
        chat_id: str,
        *,
        speaker: str,
        content: str,
        speaker_seat: int | None = None,
        god: bool = False,
        source: str | None = None,
        channel_id: str | None = None,
        request_id: str | None = None,
        trigger_message_id: str | None = None,
    ) -> WerewolfPrivateChatMessage:
        chat = self._find_chat(chat_id)
        self._assert_can_access(chat, requester_seat=speaker_seat, god=god)
        message = WerewolfPrivateChatMessage(
            simulation_id=self.engine.simulation.id,
            chat_id=chat_id,
            channel_id=channel_id,
            request_id=request_id,
            trigger_message_id=trigger_message_id,
            speaker=speaker,
            speaker_seat=speaker_seat,
            content=content,
            source=source or ("human" if god or speaker_seat is not None else "system"),
        )
        chat.messages.append(message)
        event_type = "WOLF_CHAT_MESSAGE" if chat.chat_type == "wolf" else "PRIVATE_CHAT_MESSAGE"
        self._record(event_type, {
            "chat_id": chat_id,
            "channel_id": channel_id,
            "request_id": request_id,
            "trigger_message_id": trigger_message_id,
            "speaker": speaker,
            "speaker_seat": speaker_seat,
            "content": content,
        })
        if chat.chat_type == "wolf" and hasattr(self.engine, "memory_store"):
            entry = f"{speaker}: {content}"
            for wolf_seat in chat.participants:
                memory = self.engine.memory_store.get_or_create(wolf_seat)
                if entry not in memory.wolf_chat:
                    memory.wolf_chat.append(entry)
                if entry not in memory.wolf_messages:
                    memory.wolf_messages.append(entry)
        elif hasattr(self.engine, "memory_store"):
            entry = f"{speaker}: {content}"
            for participant in chat.participants:
                memory = self.engine.memory_store.get_or_create(participant)
                if entry not in memory.private_messages:
                    memory.private_messages.append(entry)
        return message

    def list_visible_chats(
        self,
        *,
        requester_seat: int | None = None,
        god: bool = False,
    ) -> list[WerewolfPrivateChat]:
        chats = list(self.engine.private_chats.values())
        if god:
            return chats
        return [
            chat for chat in chats
            if requester_seat is not None and requester_seat in chat.participants
        ]

    def _find_chat(self, chat_id: str) -> WerewolfPrivateChat:
        chat = self.engine.private_chats.get(chat_id)
        if chat is None:
            raise KeyError("Private chat not found.")
        return chat

    @staticmethod
    def _assert_can_access(
        chat: WerewolfPrivateChat,
        *,
        requester_seat: int | None,
        god: bool,
    ) -> None:
        if god:
            return
        if requester_seat is None or requester_seat not in chat.participants:
            raise PermissionError("This private chat is not visible to this seat.")

    def _record(self, event_type: str, payload: dict) -> SimulationEvent:
        return self.engine.record_event(event_type, payload)
