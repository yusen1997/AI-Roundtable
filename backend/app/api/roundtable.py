import json
import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.database.memory import save_discussion
from app.database.session_memory import (
    create_session,
    save_message,
    save_round_summary,
)

from app.models.chat import (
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
from app.auth.dependencies import get_current_user
from app.models.user import User


router = APIRouter(
    prefix="/api/roundtable",
    tags=["Roundtable"],
)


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
