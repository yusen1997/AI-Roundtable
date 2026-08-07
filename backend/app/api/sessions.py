from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.database.session_memory import (
    get_messages,
    get_session,
    save_message,
)
from app.models.chat import ChatMessage, ParticipantConfig
from app.models.session import SessionMessage
from app.providers.factory import create_provider


router = APIRouter(
    prefix="/api/session",
    tags=["Sessions"],
)


class ContinueSessionRequest(BaseModel):
    message: str = Field(
        min_length=1,
        max_length=4000,
        description=(
            "Message used to continue the session.\n"
            "用于继续会话的消息。"
        ),
    )


@router.get("/{session_id}")
async def get_session_by_id(session_id: str):
    session = get_session(session_id)

    if session is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "Session not found.\n"
                "未找到该会话。"
            ),
        )

    return {
        "session": session,
        "messages": get_messages(session_id),
    }


@router.post("/{session_id}/continue")
async def continue_session(
    session_id: str,
    request: ContinueSessionRequest,
):
    session = get_session(session_id)

    if session is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "Session not found.\n"
                "未找到该会话。"
            ),
        )

    if not session.participants:
        raise HTTPException(
            status_code=400,
            detail=(
                "The session has no AI participants.\n"
                "该会话没有AI参与者。"
            ),
        )

    user_message = save_message(
        SessionMessage(
            session_id=session_id,
            speaker="user",
            role="user",
            content=request.message,
            round_number=None,
            message_type="chat",
        )
    )

    provider = create_provider(
        ParticipantConfig.model_validate(
            session.participants[0]
        )
    )

    provider_messages = [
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
        for message in get_messages(session_id)
    ]

    reply = await provider.generate(
        provider_messages,
        discussion_style="meeting",
    )

    ai_message = save_message(
        SessionMessage(
            session_id=session_id,
            speaker=provider.name,
            role="assistant",
            content=reply.content,
            round_number=None,
            message_type="chat",
        )
    )

    return {
        "session_id": session_id,
        "message": ai_message,
    }
