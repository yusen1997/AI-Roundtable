import json
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.database.session_memory import create_session, get_session
from app.models.chat import ParticipantConfig
from app.models.session import Session, SessionMessage
from app.orchestrator.chatroom import ChatRoomOrchestrator


router = APIRouter(
    prefix="/api/chatroom",
    tags=["Chat Room"],
)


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
) -> ChatRoomResponse:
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
    ).run(request.message)

    return ChatRoomResponse(
        session_id=session_id,
        messages=messages,
    )


@router.post("/{session_id}/message/stream")
async def stream_chatroom_message(
    session_id: str,
    request: ChatRoomMessageRequest,
):
    session = get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found.\n未找到该会话。")
    if session.mode != "open_chat":
        raise HTTPException(
            status_code=400,
            detail="The session is not an Open Conversation.\n该会话不是自由交流模式。",
        )

    participants = [
        ParticipantConfig.model_validate(participant)
        for participant in session.participants
    ]
    orchestrator = ChatRoomOrchestrator(session=session, participants=participants)

    async def events():
        async for event in orchestrator.run_events(request.message):
            payload = {
                **event,
                "message": (
                    event["message"].model_dump(mode="json")
                    if event.get("message") is not None
                    else None
                ),
            }
            yield "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
