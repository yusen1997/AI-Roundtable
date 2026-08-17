import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.database.memory import save_discussion
from app.database.session_memory import (
    create_session,
    get_messages,
    get_session,
    save_message,
    save_round_summary,
)

from app.models.chat import (
    ChatMessage,
    ParticipantConfig,
    RoundtableRequest,
    RoundtableResponse,
    RoundtableTurn,
)

from app.models.discussion import Discussion
from app.models.session import RoundSummary, Session, SessionMessage

from app.orchestrator.roundtable import (
    RoundtableOrchestrator,
)

from app.providers.factory import create_provider
from app.providers.errors import provider_model, summarize_provider_error
from app.auth.dependencies import get_current_user
from app.models.user import User
from app.services.context_builder import build_context


router = APIRouter(
    prefix="/api/roundtable",
    tags=["Roundtable"],
)


class RetrySummaryRequest(BaseModel):
    round_number: int = Field(ge=1)


def current_user_id(current_user: User | object) -> int | None:
    """Keep direct route-function calls compatible with pre-auth tests."""
    return current_user.id if isinstance(current_user, User) else None


def create_structured_session(
    request: RoundtableRequest,
    session_id: str,
) -> Session:
    session = create_session(
        Session(
            id=session_id,
            mode="structured",
            title=request.topic[:200],
            participants=[
                participant.model_dump()
                for participant in request.participants
            ],
        )
    )
    save_message(
        SessionMessage(
            session_id=session_id,
            speaker="user",
            role="user",
            content=request.topic,
            round_number=0,
            message_type="discussion",
        )
    )
    return session


def save_completed_turn(
    session_id: str,
    turn: RoundtableTurn,
    *,
    is_summary: bool = False,
) -> None:
    if turn.status != "completed" or turn.message is None:
        return

    save_message(
        SessionMessage(
            session_id=session_id,
            speaker=turn.speaker,
            role="assistant",
            content=turn.message.content,
            round_number=turn.round_number,
            message_type="summary" if is_summary else "discussion",
            truncated=turn.truncated,
        )
    )
    if is_summary:
        save_round_summary(
            session_id,
            RoundSummary(
                round_number=turn.round_number,
                content=turn.message.content,
            ),
        )


def build_roundtable_orchestrator(
    request: RoundtableRequest,
    session: Session,
    user_id: int | None = None,
) -> tuple[RoundtableOrchestrator, str | None]:
    participant_providers = []
    moderator_provider = None
    for participant in request.participants:
        provider = (
            create_provider(participant, user_id=user_id)
            if user_id is not None
            else create_provider(participant)
        )
        provider.response_style = request.response_style
        if participant.persona_type == "moderator":
            moderator_provider = provider
        else:
            participant_providers.append(provider)

    orchestrator = RoundtableOrchestrator(
        providers=participant_providers,
        moderator_provider=moderator_provider,
        session=session,
        discussion_style=request.discussion_style,
        turn_timeout_seconds=120.0,
        max_retries=1,
    )
    return orchestrator, moderator_provider.name if moderator_provider else None


def _participant_configs_from_session(session: Session) -> list[ParticipantConfig]:
    return [
        ParticipantConfig.model_validate(participant)
        for participant in session.participants
    ]


def _moderator_config(participants: list[ParticipantConfig]) -> ParticipantConfig:
    if not participants:
        raise HTTPException(
            status_code=400,
            detail=(
                "No participants are saved for this discussion.\n"
                "该讨论没有保存参与者配置。"
            ),
        )
    return next(
        (
            participant
            for participant in reversed(participants)
            if participant.persona_type == "moderator"
        ),
        participants[-1],
    )


def _messages_for_summary_retry(
    session_id: str,
    round_number: int,
    moderator_name: str,
) -> list[ChatMessage]:
    stored_messages = get_messages(session_id)
    current_round_messages = []
    for message in stored_messages:
        if (
            message.role == "assistant"
            and message.round_number == round_number
            and message.message_type == "discussion"
            and message.speaker != moderator_name
        ):
            current_round_messages.append(
                ChatMessage(
                    role="assistant",
                    speaker=message.speaker,
                    content=message.content,
                    round_number=round_number,
                    truncated=message.truncated,
                )
            )
    return current_round_messages


@router.post(
    "/run",
    response_model=RoundtableResponse,
)
async def run_roundtable(
    request: RoundtableRequest,
    current_user: User = Depends(get_current_user),
) -> RoundtableResponse:

    discussion_id = str(
        uuid.uuid4()
    )

    session = create_structured_session(
        request,
        discussion_id,
    )

    orchestrator, moderator_name = build_roundtable_orchestrator(
        request, session, user_id=current_user_id(current_user)
    )

    turns = await orchestrator.run(
        topic=request.topic,
        rounds=request.rounds,
    )

    for turn in turns:
        save_completed_turn(
            discussion_id,
            turn,
            is_summary=turn.speaker == moderator_name,
        )

    discussion = Discussion(
        id=discussion_id,
        topic=request.topic,
        models=[
            participant.model
            for participant in request.participants
        ],
        rounds=request.rounds,
        turns=turns,
        round_summaries=session.round_summaries,
    )

    save_discussion(
        discussion
    )

    return RoundtableResponse(
        discussion_id=discussion_id,
        topic=request.topic,
        rounds=request.rounds,
        turns=turns,
    )


@router.post(
    "/stream",
)
async def stream_roundtable(
    request: RoundtableRequest,
    current_user: User = Depends(get_current_user),
):

    discussion_id = str(
        uuid.uuid4()
    )

    session = create_structured_session(
        request,
        discussion_id,
    )

    orchestrator, moderator_name = build_roundtable_orchestrator(
        request, session, user_id=current_user_id(current_user)
    )

    async def event_generator():

        completed_turns: list[
            RoundtableTurn
        ] = []

        yield "data: " + json.dumps(
            {"type": "discussion_started", "discussion_id": discussion_id},
            ensure_ascii=False,
        ) + "\n\n"

        async for event in orchestrator.stream(
            topic=request.topic,
            rounds=request.rounds,
        ):

            if event["type"] in {"done", "summary", "error"}:

                turn = event["turn"]

                completed_turns.append(
                    turn
                )

                if event["type"] in {"done", "summary"}:
                    save_completed_turn(
                        discussion_id,
                        turn,
                        is_summary=event["type"] == "summary",
                    )

                payload = {
                    **event,
                    "turn": turn.model_dump(mode="json"),
                }

            else:

                payload = event

            yield (
                "data: "
                + json.dumps(
                    payload,
                    ensure_ascii=False,
                )
                + "\n\n"
            )

        discussion = Discussion(
            id=discussion_id,
            topic=request.topic,
            models=[
                participant.model
                for participant in request.participants
            ],
            rounds=request.rounds,
            turns=completed_turns,
            round_summaries=session.round_summaries,
        )

        save_discussion(
            discussion
        )

        yield (
            "data: "
            + json.dumps(
                {
                    "type": "discussion_completed",
                    "discussion_id": discussion_id,
                },
                ensure_ascii=False,
            )
            + "\n\n"
        )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{discussion_id}/summary/retry")
async def retry_round_summary(
    discussion_id: str,
    request: RetrySummaryRequest,
    current_user: User = Depends(get_current_user),
):
    session = get_session(discussion_id)
    if session is None or session.mode != "structured":
        raise HTTPException(
            status_code=404,
            detail="Discussion session not found.\n未找到该讨论会话。",
        )

    participants = _participant_configs_from_session(session)
    moderator_config = _moderator_config(participants)
    provider = create_provider(
        moderator_config,
        user_id=current_user_id(current_user),
    )
    provider.response_style = "normal"

    current_round_messages = _messages_for_summary_retry(
        discussion_id,
        request.round_number,
        provider.name,
    )
    if not current_round_messages:
        raise HTTPException(
            status_code=400,
            detail=(
                "No completed participant turns found for this round.\n"
                "该轮没有可用于总结的已完成AI发言。"
            ),
        )

    turn = RoundtableTurn(
        round_number=request.round_number,
        speaker=provider.name,
        status="generating",
    )
    try:
        reply = await provider.generate(
            build_context(
                session,
                current_round_messages,
                original_topic=session.title,
                include_previous_summary=False,
            ),
            discussion_style="meeting",
        )
        reply.round_number = request.round_number
        turn.message = reply
        turn.status = "completed"
        turn.truncated = reply.truncated
        save_completed_turn(discussion_id, turn, is_summary=True)
    except Exception as error:
        error_info = summarize_provider_error(
            provider_name=provider.name,
            model=provider_model(provider),
            error=error,
        )
        turn.status = "failed"
        turn.error = error_info.message
        turn.error_type = error_info.error_type
        turn.error_detail = error_info.detail

    return {
        "discussion_id": discussion_id,
        "turn": turn.model_dump(mode="json"),
    }
