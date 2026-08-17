import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.database.session_memory import create_session, get_session
from app.auth.dependencies import get_current_user
from app.models.chat import ParticipantConfig
from app.models.session import Session, SessionMessage
from app.models.user import User
from app.orchestrator.chatroom import ChatRoomOrchestrator


router = APIRouter(
    prefix="/api/chatroom",
    tags=["Chat Room"],
)
logger = logging.getLogger(__name__)


class CreateChatRoomRequest(BaseModel):
    participants: list[ParticipantConfig] = Field(
        min_length=1,
        description=(
            "AI participants in the group chat.\n"
            "群聊中的AI参与者。"
        ),
    )


class ChatRoomMessageRequest(BaseModel):
    message: str = Field(
        min_length=1,
        max_length=4000,
        description=(
            "User message sent to the group chat.\n"
            "发送到群聊的用户消息。"
        ),
    )


class ChatRoomResponse(BaseModel):
    session_id: str
    messages: list[SessionMessage]


def current_user_id(current_user: User | object) -> int | None:
    """Keep direct route-function calls compatible with pre-auth tests."""
    return current_user.id if isinstance(current_user, User) else None


def serialize_message(
    message: Any,
    *,
    event: dict,
    session_id: str,
) -> dict | str | None:
    """Serialize ChatRoom SSE message payloads without assuming one type.

    Current event contract:
    - done.message is a JSON object shaped like SessionMessage.
    - error.message is a human-readable string.
    - status/token events do not carry a message payload.
    """
    if message is None:
        return None

    if hasattr(message, "model_dump"):
        return message.model_dump(mode="json")

    if isinstance(message, dict):
        return message

    if isinstance(message, str):
        if event.get("type") == "done":
            return {
                "session_id": session_id,
                "speaker": event.get("speaker") or "assistant",
                "role": "assistant",
                "content": message,
                "round_number": None,
                "mentions": None,
                "message_type": "chat",
                "truncated": bool(event.get("truncated", False)),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        return message

    raise TypeError(
        "Unsupported ChatRoom SSE message type: "
        f"{type(message).__name__}"
    )


def serialize_chatroom_event(
    event: dict,
    *,
    session_id: str,
) -> dict:
    payload = dict(event)
    payload["message"] = serialize_message(
        event.get("message"),
        event=event,
        session_id=session_id,
    )
    return payload


@router.post("/create")
async def create_chatroom(
    request: CreateChatRoomRequest,
):
    session_id = str(uuid.uuid4())
    create_session(
        Session(
            id=session_id,
            mode="open_chat",
            title="Open Conversation / 自由交流",
            participants=[
                participant.model_dump()
                for participant in request.participants
            ],
        )
    )

    return {
        "session_id": session_id,
    }


@router.post(
    "/{session_id}/message",
    response_model=ChatRoomResponse,
)
async def send_chatroom_message(
    session_id: str,
    request: ChatRoomMessageRequest,
    current_user: User = Depends(get_current_user),
) -> ChatRoomResponse:
    logger.warning("[CHATROOM] user message received")
    logger.warning(
        "[CHATROOM] session_id=%s message_length=%s",
        session_id,
        len(request.message),
    )
    session = get_session(session_id)

    if session is None:
        raise HTTPException(
            status_code=404,
            detail="Session not found.\n未找到该会话。",
        )

    if session.mode != "open_chat":
        raise HTTPException(
            status_code=400,
            detail=(
                "The session is not an Open Conversation.\n"
                "该会话不是自由交流模式。"
            ),
        )

    participants = [
        ParticipantConfig.model_validate(participant)
        for participant in session.participants
    ]
    messages = await ChatRoomOrchestrator(
        session=session,
        participants=participants,
        user_id=current_user_id(current_user),
    ).run(request.message)

    return ChatRoomResponse(
        session_id=session_id,
        messages=messages,
    )


@router.post("/{session_id}/message/stream")
async def stream_chatroom_message(
    session_id: str,
    request: ChatRoomMessageRequest,
    current_user: User = Depends(get_current_user),
):
    logger.warning("[CHATROOM] stream message received")
    logger.warning(
        "[CHATROOM] session_id=%s message_length=%s",
        session_id,
        len(request.message),
    )
    session = get_session(session_id)
    if session is None:
        raise HTTPException(
            status_code=404,
            detail="Session not found.\n未找到该会话。",
        )
    if session.mode != "open_chat":
        raise HTTPException(
            status_code=400,
            detail="The session is not an Open Conversation.\n该会话不是自由交流模式。",
        )

    participants = [
        ParticipantConfig.model_validate(participant)
        for participant in session.participants
    ]
    orchestrator = ChatRoomOrchestrator(
        session=session,
        participants=participants,
        user_id=current_user_id(current_user),
    )

    async def events():
        async for event in orchestrator.run_events(request.message):
            payload = serialize_chatroom_event(event, session_id=session_id)
            logger.warning(
                "[CHATROOM] SSE emitting event: type=%s speaker=%s has_message=%s",
                payload.get("type"),
                payload.get("speaker"),
                payload.get("message") is not None,
            )
            yield "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
