import json
import uuid

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.database.memory import save_discussion
from app.database.session_memory import (
    create_session,
    save_message,
    save_session_summary,
)

from app.models.chat import (
    RoundtableRequest,
    RoundtableResponse,
    RoundtableTurn,
)

from app.models.discussion import Discussion
from app.models.session import Session, SessionMessage

from app.orchestrator.roundtable import (
    RoundtableOrchestrator,
)

from app.providers.factory import create_provider


router = APIRouter(
    prefix="/api/roundtable",
    tags=["Roundtable"],
)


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
        )
    )
    if is_summary:
        save_session_summary(session_id, turn.message.content)


def build_roundtable_orchestrator(
    request: RoundtableRequest,
    session: Session,
) -> tuple[RoundtableOrchestrator, str | None]:
    participant_providers = []
    moderator_provider = None
    for participant in request.participants:
        provider = create_provider(participant)
        provider.response_length = request.response_length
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
) -> RoundtableResponse:

    discussion_id = str(
        uuid.uuid4()
    )

    session = create_structured_session(
        request,
        discussion_id,
    )

    orchestrator, moderator_name = build_roundtable_orchestrator(request, session)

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
):

    discussion_id = str(
        uuid.uuid4()
    )

    session = create_structured_session(
        request,
        discussion_id,
    )

    orchestrator, moderator_name = build_roundtable_orchestrator(request, session)

    async def event_generator():

        completed_turns: list[
            RoundtableTurn
        ] = []

        async for event in orchestrator.stream(
            topic=request.topic,
            rounds=request.rounds,
        ):

            if event["type"] == "turn":

                turn = event["turn"]

                completed_turns.append(
                    turn
                )

                save_completed_turn(
                    discussion_id,
                    turn,
                    is_summary=turn.speaker == moderator_name,
                )

                payload = {
                    "type": "turn",
                    "turn": turn.model_dump(),
                }

            else:

                payload = event

            yield (
                json.dumps(
                    payload,
                    ensure_ascii=False,
                )
                + "\n"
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
        )

        save_discussion(
            discussion
        )

        yield (
            json.dumps(
                {
                    "type": "discussion_completed",
                    "discussion_id": discussion_id,
                },
                ensure_ascii=False,
            )
            + "\n"
        )

    return StreamingResponse(
        event_generator(),
        media_type="application/x-ndjson",
    )
