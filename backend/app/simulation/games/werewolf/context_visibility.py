from dataclasses import dataclass
from typing import Any

from app.simulation.games.werewolf.private_chat import (
    WerewolfPrivateChat,
    WerewolfPrivateChatService,
)
from app.simulation.models import InformationContext


@dataclass
class VisibleWerewolfContext:
    public_history: list[str]
    private_history: list[str]
    private_information: list[str]
    memory: dict
    visible_information: InformationContext
    source_matrix: dict[str, dict]


def _message_entry(message) -> str:
    return f"{message.speaker}: {message.content}"


def _chat_entry(message) -> str:
    return f"{message.speaker}: {message.content}"


def _is_seat_private_chat(chat: WerewolfPrivateChat, seat_number: int) -> bool:
    return (
        chat.chat_type == f"private:seat{seat_number}"
        or (
            chat.chat_type == "god_seat"
            and len(chat.participants) == 1
            and chat.participants[0] == seat_number
        )
    )


def _source_entry(visible: bool, count: int = 0, reason: str = "") -> dict:
    return {
        "visible": visible,
        "count": count if visible else 0,
        "reason": reason,
    }


def build_visible_context(
    engine: Any,
    *,
    viewer_seat: int,
    current_phase: str,
    conversation,
    private_chats: WerewolfPrivateChatService | None = None,
) -> VisibleWerewolfContext:
    seat = engine.get_seat_by_number(viewer_seat)
    role = engine.game_state.roles.get(viewer_seat, seat.role)
    seat_id = seat.id
    private_chats = private_chats or WerewolfPrivateChatService(engine)

    public_history = [_message_entry(message) for message in conversation.list_messages()]
    private_history: list[str] = []
    wolf_history: list[str] = []
    role_history: list[str] = []
    seat_private_history: list[str] = []

    source_matrix: dict[str, dict] = {
        "Public Hall": _source_entry(True, len(public_history), "Visible to all seats."),
    }

    for chat in private_chats.list_visible_chats(god=True):
        entries = [_chat_entry(message) for message in chat.messages]
        if chat.chat_type == "wolf":
            visible = role == "werewolf" and viewer_seat in chat.participants
            source_matrix["Wolf Chat"] = _source_entry(
                visible,
                len(entries),
                "Only wolves and God can see this channel.",
            )
            if visible:
                wolf_history.extend(entries)
                private_history.extend(entries)
            continue

        if chat.chat_type in {"seer", "witch", "hunter", "guard"}:
            visible = chat.chat_type == role and viewer_seat in chat.participants
            label = f"{chat.chat_type.title()} Private"
            source_matrix[label] = _source_entry(
                visible,
                len(entries),
                "Only the role holder and God can see this channel.",
            )
            if visible:
                role_history.extend(entries)
                private_history.extend(entries)
            continue

        if _is_seat_private_chat(chat, viewer_seat):
            source_matrix[f"Private Seat {viewer_seat}"] = _source_entry(
                True,
                len(entries),
                "God-to-seat private chat for this player.",
            )
            seat_private_history.extend(entries)
            private_history.extend(entries)
        elif chat.chat_type.startswith("private:seat") or chat.chat_type == "god_seat":
            label = f"Other Private Chat {chat.id[:8]}"
            source_matrix[label] = _source_entry(
                False,
                len(entries),
                "Other players' private chats are hidden.",
            )

    private_information = list(engine.state.information.private_information.get(seat_id, []))
    memory = engine.memory_store.visible_for_seat(viewer_seat)
    memory_payload = {
        "seat_number": viewer_seat,
        "role": role,
        "teammates": list(memory.teammates) if role == "werewolf" else [],
        "known_facts": list(memory.known_facts),
        "own_actions": list(memory.own_actions),
        "public_messages": list(public_history),
        "private_messages": list(private_history),
        "wolf_messages": list(wolf_history) if role == "werewolf" else [],
        "role_private_messages": role_history,
        "seat_private_messages": seat_private_history,
        "publicly_announced_deaths": list(
            getattr(engine.conversation_v5_state, "public_announced_deaths", [])
        ),
        "public_vote_results": list(memory.public_vote_results),
    }

    visible = InformationContext(
        public_information=[
            f"Current phase: {current_phase}",
            f"Alive players: {engine.game_state.alive_players}",
            f"Publicly announced deaths: {memory_payload['publicly_announced_deaths']}",
            "Public knowledge comes only from Public Hall, vote results and God announcements.",
        ],
        private_information={seat_id: private_information},
        visible_to=[seat_id],
    )
    return VisibleWerewolfContext(
        public_history=public_history,
        private_history=private_history,
        private_information=private_information,
        memory=memory_payload,
        visible_information=visible,
        source_matrix=source_matrix,
    )


def build_channel_context(
    engine: Any,
    *,
    viewer_seat: int,
    current_phase: str,
    conversation,
    channel_id: str,
    private_chats: WerewolfPrivateChatService | None = None,
) -> VisibleWerewolfContext:
    """Build the single AI context for a channel response.

    The context is filtered by backend-owned channel visibility. Backend/AI
    callers should use this instead of handing full private chat history to a
    model and asking it to ignore hidden information.
    """
    private_chats = private_chats or WerewolfPrivateChatService(engine)
    context = build_visible_context(
        engine,
        viewer_seat=viewer_seat,
        current_phase=current_phase,
        conversation=conversation,
        private_chats=private_chats,
    )
    if channel_id == "public":
        context.memory["active_channel"] = "public"
        context.memory["active_channel_history"] = list(context.public_history)
        return context

    channel_history: list[str] = []
    for chat in private_chats.list_visible_chats(god=True):
        is_active_channel = (
            chat.id == channel_id
            or chat.chat_type == channel_id
            or (channel_id == "wolves" and chat.chat_type == "wolf")
        )
        if not is_active_channel:
            continue
        if viewer_seat not in chat.participants:
            context.source_matrix[f"Blocked Channel {channel_id}"] = _source_entry(
                False,
                len(chat.messages),
                "Viewer is not a member of this channel.",
            )
            continue
        channel_history = [_chat_entry(message) for message in chat.messages]
        break

    context.private_history = channel_history
    context.memory["active_channel"] = channel_id
    context.memory["active_channel_history"] = list(channel_history)
    return context


def build_god_context_inspector(
    engine: Any,
    *,
    viewer_seat: int,
    current_phase: str,
    conversation,
    private_chats: WerewolfPrivateChatService | None = None,
    include_messages: bool = False,
) -> dict:
    context = build_visible_context(
        engine,
        viewer_seat=viewer_seat,
        current_phase=current_phase,
        conversation=conversation,
        private_chats=private_chats,
    )
    seat = engine.get_seat_by_number(viewer_seat)
    payload = {
        "seat_number": viewer_seat,
        "role": engine.game_state.roles.get(viewer_seat, seat.role),
        "alive": seat.alive,
        "visible_sources": context.source_matrix,
        "message_counts": {
            "public": len(context.public_history),
            "private": len(context.private_history),
            "private_information": len(context.private_information),
        },
    }
    if include_messages:
        payload["messages"] = {
            "public": context.public_history,
            "private": context.private_history,
            "private_information": context.private_information,
        }
    return payload
