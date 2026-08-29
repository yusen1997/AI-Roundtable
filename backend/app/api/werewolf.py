import asyncio
import json
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.simulation.games.werewolf.actions import WerewolfAction
from app.simulation.games.werewolf.conversation import WerewolfConversationService
from app.simulation.games.werewolf.conversation_first import (
    ConversationFirstWerewolfController,
)
from app.simulation.games.werewolf.conversation_v5 import (
    SoftPhase,
    WerewolfConversationV5Controller,
    conversation_v5_snapshot,
)
from app.simulation.games.werewolf.god_mode import WerewolfGodMode
from app.simulation.games.werewolf.information import GodInformationService
from app.simulation.games.werewolf.phase_status import build_phase_status
from app.simulation.games.werewolf.private_chat import WerewolfPrivateChatService
from app.simulation.games.werewolf.random_assignment import (
    RandomAssignmentOptions,
    randomize_all,
    randomize_models,
    randomize_personas,
    randomize_roles,
    shuffle_seat_order,
)
from app.simulation.games.werewolf.result import build_werewolf_result
from app.simulation.games.werewolf.runner import WerewolfSimulationRunner
from app.simulation.games.werewolf.rules import WerewolfConfig, WerewolfGameConfig
from app.simulation.games.werewolf.sheriff import SheriffController
from app.simulation.games.werewolf.turn_controller import WerewolfTurnController
from app.simulation.manager import simulation_manager
from app.auth.jwt import decode_access_token
from app.database.users import get_user_by_id
from app.models.user import User


router = APIRouter(prefix="/api/werewolf", tags=["Werewolf"])
optional_oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


class CreateWerewolfRequest(BaseModel):
    player_count: int = Field(default=9, ge=3)
    config: dict[str, Any] = Field(default_factory=dict)
    players: list[dict[str, Any]] = Field(default_factory=list)


class SubmitWerewolfActionRequest(BaseModel):
    seat: int = Field(ge=1)
    action: dict[str, Any]


class RunNightRequest(BaseModel):
    actions: list[WerewolfAction] = Field(default_factory=list)


class RunDayRequest(BaseModel):
    actions: list[WerewolfAction] = Field(default_factory=list)
    discussion_events: list[str] = Field(default_factory=list)


class PrivateInformationRequest(BaseModel):
    target_seat: int = Field(ge=1)
    message: str = Field(min_length=1)


class CreatePrivateChatRequest(BaseModel):
    participants: list[int] = Field(default_factory=list)
    chat_type: str = "custom"


class PrivateChatMessageRequest(BaseModel):
    speaker: str = "god"
    speaker_seat: int | None = Field(default=None, ge=1)
    content: str = Field(min_length=1)
    god: bool = False


class PlayerSpeechRequest(BaseModel):
    seat: int = Field(ge=1)
    content: str = Field(min_length=1)


class ConversationMessageRequest(BaseModel):
    message_type: str = "SYSTEM"
    speaker: str = "God"
    seat_number: int | None = Field(default=None, ge=1)
    content: str = Field(min_length=1)


class StartVoteRequest(BaseModel):
    start_seat: int | None = Field(default=None, ge=1)
    direction: str = "clockwise"


class LastWordRequest(BaseModel):
    seat: int = Field(ge=1)
    content: str = Field(min_length=1)


class DiscussionStartRequest(BaseModel):
    order: list[int] = Field(default_factory=list)


class PlayerTypeRequest(BaseModel):
    seat: int = Field(ge=1)
    player_type: str = "AI"


class RandomizeRequest(BaseModel):
    seats: list[dict[str, Any]] = Field(default_factory=list)
    models: list[dict[str, Any]] = Field(default_factory=list)
    action: str = "all"
    random_seed: int | None = None
    shuffle_seats: bool = False


class DiscussionOrderRequest(BaseModel):
    start_seat: int = Field(ge=1)
    direction: str = "clockwise"


class SheriffSignupRequest(BaseModel):
    seat: int = Field(ge=1)
    participate: bool = True


class SheriffSpeechRequest(BaseModel):
    seat: int = Field(ge=1)
    content: str = Field(min_length=1)


class SheriffVoteRequest(BaseModel):
    voter: int = Field(ge=1)
    target: int = Field(ge=1)


class BadgeDecisionRequest(BaseModel):
    action: str
    target: int | None = Field(default=None, ge=1)


class SeatClaimRequest(BaseModel):
    seat: int = Field(ge=1)


class HumanSeatActionRequest(BaseModel):
    seat: int = Field(ge=1)
    action: dict[str, Any]


class HumanSpeechRequest(BaseModel):
    seat: int = Field(ge=1)
    content: str = Field(min_length=1)


class WolfDiscussionRequest(BaseModel):
    rounds: int | None = Field(default=None, ge=1, le=3)


class SeatOptionalRequest(BaseModel):
    seat: int | None = Field(default=None, ge=1)


class SoftPhaseRequest(BaseModel):
    phase: SoftPhase = "discussion"
    custom_stage: str = ""


class QueueRequest(BaseModel):
    start_seat: int = Field(ge=1)
    direction: str = "clockwise"


class RecordTargetRequest(BaseModel):
    actor_seat: int | None = Field(default=None, ge=1)
    target: int = Field(ge=1)


class RecordWitchActionRequest(BaseModel):
    actor_seat: int | None = Field(default=None, ge=1)
    action_type: str
    target: int | None = Field(default=None, ge=1)


class RecordHunterShotRequest(BaseModel):
    actor_seat: int = Field(ge=1)
    target: int | None = Field(default=None, ge=1)


class SheriffBadgeV5Request(BaseModel):
    action: str = "grant"
    seat: int | None = Field(default=None, ge=1)


class MarkSeatRequest(BaseModel):
    seat: int = Field(ge=1)
    reason: str = "manual"


class ConfirmGameEndRequest(BaseModel):
    winning_team: str | None = None


class VoteCollectionRequest(BaseModel):
    voters: list[int] = Field(default_factory=list)


def get_optional_current_user(
    token: str | None = Depends(optional_oauth2),
) -> User | None:
    if not token:
        return None
    try:
        user_id = decode_access_token(token)
    except ValueError:
        return None
    return get_user_by_id(user_id)


def require_current_user(
    current_user: User | None = Depends(get_optional_current_user),
) -> User:
    if current_user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return current_user


@router.post("/create")
async def create_werewolf_game(
    request: CreateWerewolfRequest,
    current_user: User | None = Depends(get_optional_current_user),
):
    config = _build_config(request)
    simulation_id = simulation_manager.create_simulation(
        game_type="werewolf",
        config=config,
        players=request.players or None,
    )
    engine = _get_engine(simulation_id)
    if current_user is not None:
        engine.god_owner_user_id = current_user.id
    engine.player_types = {
        seat.seat_number: seat.player_type for seat in engine.seats
    }
    return {
        "simulation_id": simulation_id,
        "status": engine.simulation.status,
        "phase": engine.game_state.phase,
        "config": _public_config(engine),
        "seats": [_public_seat(seat) for seat in engine.seats],
        "event_log": [
            event.model_dump(mode="json") for event in engine.game_state.event_history
        ],
    }


@router.post("/setup/randomize")
async def randomize_werewolf_setup(request: RandomizeRequest):
    seats = request.seats or [
        {"seat_number": index + 1, "player_type": "AI"}
        for index in range(9)
    ]
    config = WerewolfConfig.classic_9_player()
    if len(seats) != config.players_count:
        config = WerewolfConfig(
            players_count=len(seats),
            roles=_default_role_counts(len(seats)),
        )
    options = RandomAssignmentOptions(
        allow_duplicate_models=True,
        random_seed=request.random_seed,
        shuffle_seats=request.shuffle_seats,
    )
    action = request.action
    if action == "roles":
        assigned = randomize_roles(seats, config, random_seed=request.random_seed)
    elif action == "models":
        assigned = randomize_models(seats, request.models, random_seed=request.random_seed)
    elif action == "personas":
        assigned = randomize_personas(seats, random_seed=request.random_seed)
    elif action == "shuffle":
        assigned = shuffle_seat_order(seats, random_seed=request.random_seed)
    else:
        assigned = randomize_all(seats, request.models, config, options=options)
    return {"seats": assigned}


@router.get("/{simulation_id}/state")
async def get_werewolf_state(simulation_id: str):
    engine = _get_engine(simulation_id)
    return _public_state(engine)


@router.get("/{simulation_id}/phase-status")
async def get_werewolf_phase_status(simulation_id: str):
    engine = _get_engine(simulation_id)
    return build_phase_status(engine).model_dump(mode="json")


@router.get("/{simulation_id}/god-view")
async def get_werewolf_god_view(
    simulation_id: str,
    current_user: User | None = Depends(get_optional_current_user),
):
    engine = _get_engine(simulation_id)
    _assert_god_view_allowed(engine, current_user)
    return {
        **_public_state(engine),
        "roles": engine.game_state.roles,
        "private_information": engine.state.information.private_information,
        "private_chats": [
            chat.model_dump(mode="json")
            for chat in WerewolfPrivateChatService(engine).list_visible_chats(god=True)
        ],
        "memories": {
            seat_number: memory.model_dump(mode="json")
            for seat_number, memory in engine.memory_store.all_for_god().items()
        },
        "runner": _runner_status(engine),
        "god_phase": getattr(engine, "god_phase", "WAITING_START"),
        "conversation": [
            message.model_dump(mode="json")
            for message in WerewolfConversationService(engine).list_messages()
        ],
        "turn": WerewolfTurnController(engine).snapshot(),
        "phase_status": build_phase_status(engine).model_dump(mode="json"),
        "conversation_v5": conversation_v5_snapshot(engine),
        "result": (
            engine.autonomous_runner.result.model_dump(mode="json")
            if engine.autonomous_runner and engine.autonomous_runner.result
            else None
        ),
        "config": _public_config(engine),
        "hidden_state": engine.game_state.model_dump(mode="json"),
        "history": [
            event.model_dump(mode="json") for event in engine.game_state.event_history
        ],
        "seats": [seat.model_dump(mode="json") for seat in engine.seats],
    }


@router.post("/{simulation_id}/god/start")
async def start_god_hosted_mode(simulation_id: str):
    engine = _get_engine(simulation_id)
    transition = WerewolfGodMode(engine).start()
    return {
        "simulation_id": simulation_id,
        "transition": transition.model_dump(mode="json"),
        "phase": getattr(engine, "god_phase", "WAITING_START"),
    }


@router.get("/{simulation_id}/turn/status")
async def get_turn_status(simulation_id: str):
    engine = _get_engine(simulation_id)
    return WerewolfTurnController(engine).snapshot()


@router.post("/{simulation_id}/discussion/start")
async def start_ai_discussion(
    simulation_id: str,
    request: DiscussionStartRequest,
):
    engine = _get_engine(simulation_id)
    turn = WerewolfTurnController(engine).start_discussion(
        order=request.order or None,
    )
    return turn.model_dump(mode="json")


@router.post("/{simulation_id}/discussion/order")
async def set_discussion_order(
    simulation_id: str,
    request: DiscussionOrderRequest,
):
    engine = _get_engine(simulation_id)
    if request.direction not in {"clockwise", "counter_clockwise"}:
        raise HTTPException(status_code=400, detail="Invalid discussion direction.")
    from app.simulation.games.werewolf.voting import build_discussion_order

    order = build_discussion_order(
        engine.game_state.alive_players,
        start_seat=request.start_seat,
        direction=request.direction,
    )
    turn = WerewolfTurnController(engine).start_discussion(order=order.order)
    return {
        "discussion_order": order.model_dump(mode="json"),
        "turn": turn.model_dump(mode="json"),
    }


@router.post("/{simulation_id}/speaker/next")
async def generate_next_ai_speaker(simulation_id: str):
    engine = _get_engine(simulation_id)
    turn = await WerewolfTurnController(engine).generate_next_speech()
    return turn.model_dump(mode="json")


@router.post("/{simulation_id}/ai-vote/start")
async def start_ai_vote(simulation_id: str):
    engine = _get_engine(simulation_id)
    turn = await WerewolfTurnController(engine).generate_votes()
    return turn.model_dump(mode="json")


@router.post("/{simulation_id}/night-action/start")
async def start_ai_night_actions(simulation_id: str):
    engine = _get_engine(simulation_id)
    turn = await WerewolfTurnController(engine).generate_night_actions()
    return turn.model_dump(mode="json")


@router.post("/{simulation_id}/wolf-discussion/run")
async def run_wolf_discussion(
    simulation_id: str,
    request: WolfDiscussionRequest,
):
    engine = _get_engine(simulation_id)
    messages = await ConversationFirstWerewolfController(engine).run_wolf_discussion_rounds(
        rounds=request.rounds,
    )
    return {
        "simulation_id": simulation_id,
        "messages": messages,
        "phase_status": build_phase_status(engine).model_dump(mode="json"),
    }


@router.post("/{simulation_id}/wolf-kill/decide")
async def decide_wolf_kill(simulation_id: str):
    engine = _get_engine(simulation_id)
    decision = await ConversationFirstWerewolfController(engine).decide_wolf_kill()
    return {
        "simulation_id": simulation_id,
        "decision": decision.model_dump(mode="json"),
        "phase_status": build_phase_status(engine).model_dump(mode="json"),
    }


@router.post("/{simulation_id}/public-speech/{seat_number}")
async def generate_public_speech(
    simulation_id: str,
    seat_number: int,
):
    engine = _get_engine(simulation_id)
    message = await ConversationFirstWerewolfController(engine).generate_public_speech(
        seat_number,
    )
    return {
        "simulation_id": simulation_id,
        "message": message,
        "phase_status": build_phase_status(engine).model_dump(mode="json"),
    }


@router.post("/{simulation_id}/seer/interact")
async def run_seer_private_interaction(
    simulation_id: str,
    request: SeatOptionalRequest,
):
    engine = _get_engine(simulation_id)
    result = await ConversationFirstWerewolfController(engine).run_seer_private_interaction(
        seat_number=request.seat,
    )
    return {
        "simulation_id": simulation_id,
        **result,
        "phase_status": build_phase_status(engine).model_dump(mode="json"),
    }


@router.post("/{simulation_id}/witch/interact")
async def run_witch_private_interaction(
    simulation_id: str,
    request: SeatOptionalRequest,
):
    engine = _get_engine(simulation_id)
    result = await ConversationFirstWerewolfController(engine).run_witch_private_interaction(
        seat_number=request.seat,
    )
    return {
        "simulation_id": simulation_id,
        **result,
        "phase_status": build_phase_status(engine).model_dump(mode="json"),
    }


@router.post("/{simulation_id}/last-word/generate")
async def generate_ai_last_word(
    simulation_id: str,
    request: SeatOptionalRequest,
):
    engine = _get_engine(simulation_id)
    seat_number = request.seat
    if seat_number is None:
        if engine.game_state.executed_players:
            seat_number = engine.game_state.executed_players[-1]
        elif engine.game_state.dead_players:
            seat_number = engine.game_state.dead_players[-1]
        else:
            raise HTTPException(status_code=400, detail="No eliminated player available.")
    message = await ConversationFirstWerewolfController(engine).generate_last_word(
        seat_number,
    )
    return {
        "simulation_id": simulation_id,
        "message": message,
        "phase_status": build_phase_status(engine).model_dump(mode="json"),
    }


@router.post("/{simulation_id}/day/announce")
async def announce_day(simulation_id: str):
    engine = _get_engine(simulation_id)
    deaths = list(engine.game_state.last_night_deaths)
    content = (
        "Day breaks. No player died last night."
        if not deaths
        else "Day breaks. Last night, "
        + ", ".join(f"Seat {seat}" for seat in deaths)
        + " died."
    )
    message = WerewolfConversationService(engine).announcement(content)
    engine.record_event("DAY_PUBLIC_ANNOUNCEMENT", {
        "dead_players": deaths,
        "message_id": message.id,
    })
    return message.model_dump(mode="json")


@router.post("/{simulation_id}/seat/player-type")
async def set_seat_player_type(
    simulation_id: str,
    request: PlayerTypeRequest,
):
    engine = _get_engine(simulation_id)
    if request.player_type not in {"AI", "HUMAN"}:
        raise HTTPException(status_code=400, detail="player_type must be AI or HUMAN.")
    turn = WerewolfTurnController(engine).set_player_type(
        seat_number=request.seat,
        player_type=request.player_type,
    )
    seat = engine.get_seat_by_number(request.seat)
    seat.player_type = request.player_type
    return turn.model_dump(mode="json")


@router.post("/{simulation_id}/join")
async def join_werewolf_room(
    simulation_id: str,
    current_user: User = Depends(require_current_user),
):
    engine = _get_engine(simulation_id)
    return {
        "simulation_id": simulation_id,
        "user_id": current_user.id,
        "available_human_seats": [
            seat.seat_number
            for seat in engine.seats
            if seat.player_type == "HUMAN" and seat.owner_user_id is None
        ],
    }


@router.post("/{simulation_id}/seat/{seat_number}/claim")
async def claim_human_seat(
    simulation_id: str,
    seat_number: int,
    current_user: User = Depends(require_current_user),
):
    engine = _get_engine(simulation_id)
    seat = engine.get_seat_by_number(seat_number)
    if seat.player_type != "HUMAN":
        raise HTTPException(status_code=400, detail="Seat is not configured as HUMAN.")
    if seat.owner_user_id is not None and seat.owner_user_id != current_user.id:
        raise HTTPException(status_code=409, detail="Seat is already claimed.")
    seat.owner_user_id = current_user.id
    seat.presence_status = "connected"
    engine.player_types[seat_number] = "HUMAN"
    engine.record_event("HUMAN_SEAT_CLAIMED", {
        "seat_number": seat_number,
        "user_id": current_user.id,
    })
    return _player_state(engine, seat, current_user)


@router.get("/{simulation_id}/player/state")
async def get_human_player_state(
    simulation_id: str,
    seat: int,
    current_user: User = Depends(require_current_user),
):
    engine = _get_engine(simulation_id)
    owned_seat = engine.get_seat_by_number(seat)
    _assert_seat_owner(owned_seat, current_user)
    owned_seat.presence_status = "connected"
    return _player_state(engine, owned_seat, current_user)


@router.post("/{simulation_id}/human/speech")
async def submit_human_speech(
    simulation_id: str,
    request: HumanSpeechRequest,
    current_user: User = Depends(require_current_user),
):
    engine = _get_engine(simulation_id)
    seat = engine.get_seat_by_number(request.seat)
    _assert_seat_owner(seat, current_user)
    if not seat.alive:
        raise HTTPException(status_code=400, detail="Dead players cannot speak.")
    message = WerewolfConversationService(engine).player_speech(
        seat_number=request.seat,
        content=request.content,
    )
    engine.record_event("PLAYER_SPEECH", {
        "seat_number": request.seat,
        "content": request.content,
        "source": "human",
    })
    turn_state = getattr(engine, "turn_state", None)
    if turn_state is not None and turn_state.current_seat == request.seat:
        turn_state.status = "COMPLETED"
    return message.model_dump(mode="json")


@router.post("/{simulation_id}/human/vote")
async def submit_human_vote(
    simulation_id: str,
    request: HumanSeatActionRequest,
    current_user: User = Depends(require_current_user),
):
    engine = _get_engine(simulation_id)
    seat = engine.get_seat_by_number(request.seat)
    _assert_seat_owner(seat, current_user)
    action_payload = {"actor_seat": request.seat, **request.action}
    action = WerewolfAction.model_validate(action_payload)
    if action.action_type != "vote":
        raise HTTPException(status_code=400, detail="Expected vote action.")
    accepted = engine.submit_action(action)
    engine.record_event("VOTE_CAST", {
        "seat_number": request.seat,
        "target": accepted.target_seat,
        "source": "human",
    })
    return {"accepted": True, "action": accepted.model_dump(mode="json")}


@router.post("/{simulation_id}/human/action")
async def submit_human_night_action(
    simulation_id: str,
    request: HumanSeatActionRequest,
    current_user: User = Depends(require_current_user),
):
    engine = _get_engine(simulation_id)
    seat = engine.get_seat_by_number(request.seat)
    _assert_seat_owner(seat, current_user)
    action_payload = {"actor_seat": request.seat, **request.action}
    action = WerewolfAction.model_validate(action_payload)
    role_actions = {
        "werewolf": {"kill"},
        "seer": {"inspect"},
        "witch": {"save", "poison", "skip"},
        "guard": {"protect", "skip"},
        "hunter": {"shoot", "skip"},
        "villager": {"skip"},
    }
    allowed = role_actions.get(seat.role, {"skip"})
    if action.action_type not in allowed:
        raise HTTPException(status_code=400, detail="Action is not legal for this role.")
    accepted = engine.submit_action(action)
    engine.record_event("HUMAN_ACTION_SUBMITTED", {
        "seat_number": request.seat,
        "action": accepted.action_type,
        "target": accepted.target_seat,
    })
    return {"accepted": True, "action": accepted.model_dump(mode="json")}


@router.post("/{simulation_id}/sheriff/signup/start")
async def start_sheriff_signup(simulation_id: str):
    engine = _get_engine(simulation_id)
    return {"order": SheriffController(engine).start_signup()}


@router.post("/{simulation_id}/sheriff/signup")
async def sheriff_signup(
    simulation_id: str,
    request: SheriffSignupRequest,
):
    engine = _get_engine(simulation_id)
    try:
        action = SheriffController(engine).signup(
            seat_number=request.seat,
            participate=request.participate,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return action.model_dump(mode="json")


@router.post("/{simulation_id}/sheriff/speech/start")
async def start_sheriff_speech(
    simulation_id: str,
    request: StartVoteRequest,
):
    engine = _get_engine(simulation_id)
    order = SheriffController(engine).start_candidate_speech(
        start_seat=request.start_seat,
        direction=request.direction,
    )
    return {"order": order}


@router.post("/{simulation_id}/sheriff/speech")
async def record_sheriff_speech(
    simulation_id: str,
    request: SheriffSpeechRequest,
):
    engine = _get_engine(simulation_id)
    try:
        SheriffController(engine).record_candidate_speech(
            seat_number=request.seat,
            content=request.content,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"accepted": True}


@router.post("/{simulation_id}/sheriff/withdraw")
async def sheriff_withdraw(
    simulation_id: str,
    request: SeatClaimRequest,
):
    engine = _get_engine(simulation_id)
    return SheriffController(engine).withdraw(
        seat_number=request.seat,
    ).model_dump(mode="json")


@router.post("/{simulation_id}/sheriff/vote/start")
async def start_sheriff_vote(simulation_id: str):
    engine = _get_engine(simulation_id)
    return {"voters": SheriffController(engine).start_vote()}


@router.post("/{simulation_id}/sheriff/vote")
async def sheriff_vote(
    simulation_id: str,
    request: SheriffVoteRequest,
):
    engine = _get_engine(simulation_id)
    try:
        action = SheriffController(engine).cast_vote(
            voter=request.voter,
            target=request.target,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return action.model_dump(mode="json")


@router.post("/{simulation_id}/sheriff/resolve")
async def resolve_sheriff_vote(simulation_id: str):
    engine = _get_engine(simulation_id)
    return SheriffController(engine).resolve_vote().model_dump(mode="json")


@router.post("/{simulation_id}/sheriff/badge")
async def sheriff_badge_decision(
    simulation_id: str,
    request: BadgeDecisionRequest,
):
    engine = _get_engine(simulation_id)
    try:
        SheriffController(engine).decide_badge(
            action=request.action,
            target=request.target,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "sheriff_seat": engine.game_state.sheriff_seat,
        "badge_destroyed": engine.game_state.badge_destroyed,
    }


@router.post("/{simulation_id}/god/advance")
async def advance_god_hosted_mode(simulation_id: str):
    engine = _get_engine(simulation_id)
    start_index = len(engine.game_state.event_history)
    transition = WerewolfGodMode(engine).advance()
    return {
        "simulation_id": simulation_id,
        "transition": transition.model_dump(mode="json"),
        "phase": getattr(engine, "god_phase", "WAITING_START"),
        "events": [
            event.model_dump(mode="json")
            for event in engine.game_state.event_history[start_index:]
        ],
    }


@router.post("/{simulation_id}/advance")
async def advance_werewolf_phase(simulation_id: str):
    engine = _get_engine(simulation_id)
    events = engine.advance()
    return {
        "simulation_id": simulation_id,
        "phase": engine.game_state.phase,
        "events": [event.model_dump(mode="json") for event in events],
    }


@router.post("/{simulation_id}/action")
async def submit_werewolf_action(
    simulation_id: str,
    request: SubmitWerewolfActionRequest,
):
    engine = _get_engine(simulation_id)
    action_payload = {
        "actor_seat": request.seat,
        **request.action,
    }
    action = engine.submit_action(action_payload)
    return {
        "simulation_id": simulation_id,
        "accepted": True,
        "action": action.model_dump(mode="json"),
    }


@router.get("/{simulation_id}/events")
async def get_werewolf_events(simulation_id: str):
    engine = _get_engine(simulation_id)
    return [
        event.model_dump(mode="json") for event in engine.game_state.event_history
    ]


@router.get("/{simulation_id}/conversation")
async def get_werewolf_conversation(simulation_id: str):
    engine = _get_engine(simulation_id)
    return [
        message.model_dump(mode="json")
        for message in WerewolfConversationService(engine).list_messages()
    ]


@router.get("/{simulation_id}/conversation-v5")
async def get_werewolf_conversation_v5(simulation_id: str):
    engine = _get_engine(simulation_id)
    return WerewolfConversationV5Controller(engine).snapshot()


@router.post("/{simulation_id}/conversation-v5/soft-phase")
async def set_werewolf_soft_phase(
    simulation_id: str,
    request: SoftPhaseRequest,
):
    engine = _get_engine(simulation_id)
    return WerewolfConversationV5Controller(engine).set_soft_phase(
        request.phase,
        custom_stage=request.custom_stage,
    )


@router.post("/{simulation_id}/conversation-v5/god-message")
async def post_werewolf_v5_god_message(
    simulation_id: str,
    request: ConversationMessageRequest,
):
    engine = _get_engine(simulation_id)
    result = await WerewolfConversationV5Controller(engine).god_public_message(
        request.content,
    )
    return result


@router.post("/{simulation_id}/conversation-v5/public-speech/{seat_number}")
async def generate_werewolf_v5_public_speech(
    simulation_id: str,
    seat_number: int,
):
    engine = _get_engine(simulation_id)
    message = await WerewolfConversationV5Controller(engine).generate_public_speech(
        seat_number,
        allow_dead=True,
    )
    return {
        "simulation_id": simulation_id,
        "message": message,
        "v5": conversation_v5_snapshot(engine),
    }


@router.post("/{simulation_id}/conversation-v5/queue/start")
async def start_werewolf_v5_queue(
    simulation_id: str,
    request: QueueRequest,
):
    engine = _get_engine(simulation_id)
    return WerewolfConversationV5Controller(engine).start_queue(
        start_seat=request.start_seat,
        direction=request.direction,
    )


@router.post("/{simulation_id}/conversation-v5/queue/next")
async def next_werewolf_v5_queue_speaker(simulation_id: str):
    engine = _get_engine(simulation_id)
    return await WerewolfConversationV5Controller(engine).queue_next_speaker()


@router.post("/{simulation_id}/conversation-v5/queue/skip")
async def skip_werewolf_v5_queue_speaker(simulation_id: str):
    engine = _get_engine(simulation_id)
    return WerewolfConversationV5Controller(engine).queue_skip()


@router.post("/{simulation_id}/conversation-v5/queue/stop")
async def stop_werewolf_v5_queue(simulation_id: str):
    engine = _get_engine(simulation_id)
    return WerewolfConversationV5Controller(engine).queue_stop()


@router.post("/{simulation_id}/conversation-v5/wolf-chat")
async def get_or_create_werewolf_v5_wolf_chat(simulation_id: str):
    engine = _get_engine(simulation_id)
    chat = WerewolfConversationV5Controller(engine).ensure_wolf_chat()
    return chat.model_dump(mode="json")


@router.post("/{simulation_id}/conversation-v5/role-chat/{role_id}")
async def get_or_create_werewolf_v5_role_chat(simulation_id: str, role_id: str):
    engine = _get_engine(simulation_id)
    if role_id not in {"seer", "witch", "guard"}:
        raise HTTPException(status_code=400, detail="Unsupported role chat.")
    try:
        chat = WerewolfConversationV5Controller(engine).ensure_role_chat(role_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return chat.model_dump(mode="json")


@router.post("/{simulation_id}/conversation-v5/private-chat/seat/{seat_number}")
async def get_or_create_werewolf_v5_seat_private_chat(
    simulation_id: str,
    seat_number: int,
):
    engine = _get_engine(simulation_id)
    try:
        chat = WerewolfConversationV5Controller(engine).ensure_seat_private_chat(seat_number)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return chat.model_dump(mode="json")


@router.post("/{simulation_id}/conversation-v5/private-chat/{chat_id}/god-message")
async def post_werewolf_v5_private_god_message(
    simulation_id: str,
    chat_id: str,
    request: PrivateChatMessageRequest,
):
    engine = _get_engine(simulation_id)
    try:
        result = await WerewolfConversationV5Controller(engine).god_private_message_with_auto_response(
            chat_id=chat_id,
            content=request.content,
        )
    except (KeyError, PermissionError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return result


@router.post("/{simulation_id}/conversation-v5/private-chat/{chat_id}/ai-reply")
async def generate_werewolf_v5_private_ai_reply(
    simulation_id: str,
    chat_id: str,
    request: SeatOptionalRequest,
):
    engine = _get_engine(simulation_id)
    try:
        return await WerewolfConversationV5Controller(engine).generate_private_reply(
            chat_id=chat_id,
            seat_number=request.seat,
        )
    except (KeyError, PermissionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{simulation_id}/conversation-v5/wolf-chat/round")
async def generate_werewolf_v5_wolf_chat_round(simulation_id: str):
    engine = _get_engine(simulation_id)
    return {
        "messages": await WerewolfConversationV5Controller(engine).generate_wolf_chat_round(),
        "v5": conversation_v5_snapshot(engine),
    }


@router.post("/{simulation_id}/conversation-v5/record/wolf-kill")
async def record_werewolf_v5_wolf_kill(
    simulation_id: str,
    request: RecordTargetRequest,
):
    engine = _get_engine(simulation_id)
    return WerewolfConversationV5Controller(engine).record_wolf_kill(
        actor_seat=request.actor_seat,
        target=request.target,
    )


@router.post("/{simulation_id}/conversation-v5/record/seer-check")
async def record_werewolf_v5_seer_check(
    simulation_id: str,
    request: RecordTargetRequest,
):
    engine = _get_engine(simulation_id)
    try:
        return WerewolfConversationV5Controller(engine).record_seer_check(
            actor_seat=request.actor_seat,
            target=request.target,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{simulation_id}/conversation-v5/record/witch-action")
async def record_werewolf_v5_witch_action(
    simulation_id: str,
    request: RecordWitchActionRequest,
):
    engine = _get_engine(simulation_id)
    try:
        return WerewolfConversationV5Controller(engine).record_witch_action(
            actor_seat=request.actor_seat,
            action_type=request.action_type,
            target=request.target,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{simulation_id}/conversation-v5/record/hunter-shot")
async def record_werewolf_v5_hunter_shot(
    simulation_id: str,
    request: RecordHunterShotRequest,
):
    engine = _get_engine(simulation_id)
    return WerewolfConversationV5Controller(engine).record_hunter_shot(
        actor_seat=request.actor_seat,
        target=request.target,
    )


@router.post("/{simulation_id}/conversation-v5/record/guard-protect")
async def record_werewolf_v5_guard_protect(
    simulation_id: str,
    request: RecordTargetRequest,
):
    engine = _get_engine(simulation_id)
    try:
        return WerewolfConversationV5Controller(engine).record_guard_protect(
            actor_seat=request.actor_seat,
            target=request.target,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{simulation_id}/conversation-v5/sheriff/badge")
async def update_werewolf_v5_sheriff_badge(
    simulation_id: str,
    request: SheriffBadgeV5Request,
):
    engine = _get_engine(simulation_id)
    controller = WerewolfConversationV5Controller(engine)
    try:
        if request.action == "destroy":
            return controller.destroy_sheriff_badge()
        if request.seat is None:
            raise ValueError("Badge target seat is required.")
        return controller.grant_sheriff_badge(seat_number=request.seat)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{simulation_id}/conversation-v5/vote/start")
async def start_werewolf_v5_vote_collection(
    simulation_id: str,
    request: VoteCollectionRequest | None = None,
):
    engine = _get_engine(simulation_id)
    return WerewolfConversationV5Controller(engine).start_vote_collection(
        voters=request.voters if request else None,
    )


@router.post("/{simulation_id}/conversation-v5/vote/ai")
async def collect_werewolf_v5_ai_votes(
    simulation_id: str,
    request: VoteCollectionRequest | None = None,
):
    engine = _get_engine(simulation_id)
    return await WerewolfConversationV5Controller(engine).collect_ai_votes(
        voters=request.voters if request else None,
    )


@router.get("/{simulation_id}/conversation-v5/vote/count")
async def get_werewolf_v5_vote_count(simulation_id: str):
    engine = _get_engine(simulation_id)
    controller = WerewolfConversationV5Controller(engine)
    return {"vote_counts": controller.vote_count(), "v5": controller.snapshot()}


@router.get("/{simulation_id}/conversation-v5/context-inspector/{seat_number}")
async def get_werewolf_v5_context_inspector(
    simulation_id: str,
    seat_number: int,
    include_messages: bool = False,
):
    engine = _get_engine(simulation_id)
    return WerewolfConversationV5Controller(engine).context_inspector(
        seat_number,
        include_messages=include_messages,
    )


@router.post("/{simulation_id}/conversation-v5/mark-dead")
async def mark_werewolf_v5_dead(simulation_id: str, request: MarkSeatRequest):
    engine = _get_engine(simulation_id)
    return WerewolfConversationV5Controller(engine).mark_dead(
        seat_number=request.seat,
        reason=request.reason,
    )


@router.post("/{simulation_id}/conversation-v5/mark-alive")
async def mark_werewolf_v5_alive(simulation_id: str, request: MarkSeatRequest):
    engine = _get_engine(simulation_id)
    return WerewolfConversationV5Controller(engine).mark_alive(seat_number=request.seat)


@router.post("/{simulation_id}/conversation-v5/winner/suggest")
async def suggest_werewolf_v5_winner(simulation_id: str):
    engine = _get_engine(simulation_id)
    return WerewolfConversationV5Controller(engine).suggest_winner()


@router.post("/{simulation_id}/conversation-v5/game-end/confirm")
async def confirm_werewolf_v5_game_end(
    simulation_id: str,
    request: ConfirmGameEndRequest,
):
    engine = _get_engine(simulation_id)
    return WerewolfConversationV5Controller(engine).confirm_game_end(
        request.winning_team,
    )


@router.post("/{simulation_id}/conversation/message")
async def post_werewolf_conversation_message(
    simulation_id: str,
    request: ConversationMessageRequest,
):
    engine = _get_engine(simulation_id)
    try:
        message = WerewolfConversationService(engine).add_message(
            message_type=request.message_type,
            speaker=request.speaker,
            seat_number=request.seat_number,
            content=request.content,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return message.model_dump(mode="json")


@router.get("/{simulation_id}/events/stream")
async def stream_werewolf_events(
    simulation_id: str,
    from_index: int = 0,
    follow: bool = False,
    timeout_seconds: int = 30,
):
    engine = _get_engine(simulation_id)

    async def event_generator():
        index = max(0, from_index)
        idle_ticks = 0
        max_idle_ticks = max(1, timeout_seconds * 2)

        while True:
            while index < len(engine.game_state.event_history):
                event = engine.game_state.event_history[index]
                payload = {
                    "index": index,
                    **event.model_dump(mode="json"),
                }
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                index += 1
                idle_ticks = 0

            if not follow or engine.game_state.game_over:
                break

            if idle_ticks >= max_idle_ticks:
                break
            idle_ticks += 1
            await asyncio.sleep(0.5)

        yield "data: {\"event_type\":\"REPLAY_COMPLETE\",\"payload\":{}}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/{simulation_id}/ai-game/start")
async def start_ai_game(
    simulation_id: str,
    background_tasks: BackgroundTasks,
):
    engine = _get_engine(simulation_id)
    runner = engine.autonomous_runner
    if runner is not None and runner.status in {"running", "paused"}:
        return {
            "simulation_id": simulation_id,
            "status": runner.status,
            "message": "AI game is already running.",
        }

    runner = WerewolfSimulationRunner(engine)
    engine.autonomous_runner = runner
    background_tasks.add_task(_run_autonomous_game, runner)
    return {
        "simulation_id": simulation_id,
        "status": "running",
        "message": "AI game started.",
    }


@router.post("/{simulation_id}/ai-game/pause")
async def pause_ai_game(simulation_id: str):
    runner = _get_runner(simulation_id)
    runner.pause()
    return {"simulation_id": simulation_id, "status": runner.status}


@router.post("/{simulation_id}/ai-game/resume")
async def resume_ai_game(simulation_id: str):
    runner = _get_runner(simulation_id)
    runner.resume()
    return {"simulation_id": simulation_id, "status": runner.status}


@router.post("/{simulation_id}/ai-game/stop")
async def stop_ai_game(simulation_id: str):
    runner = _get_runner(simulation_id)
    runner.stop()
    return {"simulation_id": simulation_id, "status": "stopping"}


@router.get("/{simulation_id}/ai-game/status")
async def get_ai_game_status(simulation_id: str):
    engine = _get_engine(simulation_id)
    return {
        "simulation_id": simulation_id,
        **_runner_status(engine),
    }


@router.get("/{simulation_id}/result")
async def get_werewolf_result(simulation_id: str):
    engine = _get_engine(simulation_id)
    result = (
        engine.autonomous_runner.result
        if engine.autonomous_runner and engine.autonomous_runner.result
        else build_werewolf_result(engine)
    )
    return result.model_dump(mode="json")


@router.post("/{simulation_id}/private-information")
async def send_private_information(
    simulation_id: str,
    request: PrivateInformationRequest,
):
    engine = _get_engine(simulation_id)
    event = GodInformationService(engine).send_private_information(
        target_seat=request.target_seat,
        message=request.message,
    )
    return {
        "simulation_id": simulation_id,
        "event": event.model_dump(mode="json"),
    }


@router.get("/{simulation_id}/seat/{seat_number}/information")
async def get_seat_information(simulation_id: str, seat_number: int):
    engine = _get_engine(simulation_id)
    information = GodInformationService(engine).read_for_seat(seat_number)
    return information.model_dump(mode="json")


@router.post("/{simulation_id}/private-chat/create")
async def create_private_chat(
    simulation_id: str,
    request: CreatePrivateChatRequest,
):
    engine = _get_engine(simulation_id)
    service = WerewolfPrivateChatService(engine)
    participants = request.participants
    chat_type = request.chat_type
    if chat_type == "wolf" and not participants:
        chat = service.create_wolf_chat()
    else:
        try:
            chat = service.create_chat(
                participants=participants,
                chat_type=chat_type,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return chat.model_dump(mode="json")


@router.post("/{simulation_id}/private-chat")
async def create_private_chat_alias(
    simulation_id: str,
    request: CreatePrivateChatRequest,
):
    return await create_private_chat(simulation_id, request)


@router.get("/{simulation_id}/private-chat/{chat_id}")
async def get_private_chat(
    simulation_id: str,
    chat_id: str,
    requester_seat: int | None = None,
    god: bool = False,
):
    engine = _get_engine(simulation_id)
    try:
        chat = WerewolfPrivateChatService(engine).get_chat(
            chat_id,
            requester_seat=requester_seat,
            god=god,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return chat.model_dump(mode="json")


@router.post("/{simulation_id}/private-chat/{chat_id}/message")
async def post_private_chat_message(
    simulation_id: str,
    chat_id: str,
    request: PrivateChatMessageRequest,
):
    engine = _get_engine(simulation_id)
    try:
        message = WerewolfPrivateChatService(engine).add_message(
            chat_id,
            speaker=request.speaker,
            speaker_seat=request.speaker_seat,
            content=request.content,
            god=request.god,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return message.model_dump(mode="json")


@router.post("/{simulation_id}/speech")
async def record_player_speech(
    simulation_id: str,
    request: PlayerSpeechRequest,
):
    engine = _get_engine(simulation_id)
    try:
        event = engine.record_player_speech(
            seat_number=request.seat,
            content=request.content,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return event.model_dump(mode="json")


@router.post("/{simulation_id}/last-word")
async def post_last_word(
    simulation_id: str,
    request: LastWordRequest,
):
    engine = _get_engine(simulation_id)
    message = WerewolfGodMode(engine).add_last_word(
        seat_number=request.seat,
        content=request.content,
    )
    return message.model_dump(mode="json")


@router.post("/{simulation_id}/vote/start")
async def start_werewolf_vote(
    simulation_id: str,
    request: StartVoteRequest,
):
    engine = _get_engine(simulation_id)
    if request.direction not in {"clockwise", "counter_clockwise"}:
        raise HTTPException(status_code=400, detail="Invalid voting direction.")
    order = WerewolfGodMode(engine).start_vote(
        start_seat=request.start_seat,
        direction=request.direction,
    )
    return order.model_dump(mode="json")


@router.post("/{simulation_id}/run-night")
async def run_werewolf_night(
    simulation_id: str,
    request: RunNightRequest,
):
    engine = _get_engine(simulation_id)
    start_index = len(engine.game_state.event_history)
    killed_players = engine.run_night(request.actions)
    return {
        "simulation_id": simulation_id,
        "killed_players": killed_players,
        "events": [
            event.model_dump(mode="json")
            for event in engine.game_state.event_history[start_index:]
        ],
    }


@router.post("/{simulation_id}/run-day")
async def run_werewolf_day(
    simulation_id: str,
    request: RunDayRequest,
):
    engine = _get_engine(simulation_id)
    start_index = len(engine.game_state.event_history)
    executed_player = engine.run_day(
        request.actions,
        discussion_events=request.discussion_events,
    )
    return {
        "simulation_id": simulation_id,
        "executed_player": executed_player,
        "events": [
            event.model_dump(mode="json")
            for event in engine.game_state.event_history[start_index:]
        ],
    }


def _get_engine(simulation_id: str):
    instance = simulation_manager.get_simulation(simulation_id)
    if instance is None or instance.game_type != "werewolf":
        raise HTTPException(status_code=404, detail="Werewolf simulation not found.")
    return instance.engine


def _get_runner(simulation_id: str) -> WerewolfSimulationRunner:
    engine = _get_engine(simulation_id)
    if engine.autonomous_runner is None:
        raise HTTPException(status_code=404, detail="AI game runner not started.")
    return engine.autonomous_runner


async def _run_autonomous_game(runner: WerewolfSimulationRunner) -> None:
    try:
        await runner.run()
    except Exception as exc:
        runner.status = "failed"
        runner.engine.record_event("AUTO_RUN_FAILED", {"error": str(exc)})


def _build_config(request: CreateWerewolfRequest) -> WerewolfConfig:
    if not request.config and request.player_count == 9:
        return WerewolfConfig.classic_9_player()

    if _looks_like_game_config(request.config):
        game_config_payload = {
            "player_count": request.player_count,
            **request.config,
        }
        return WerewolfGameConfig.model_validate(game_config_payload).to_engine_config()

    role_counts = {
        "werewolf": request.config.get("werewolf", request.config.get("wolves", 0)),
        "seer": request.config.get("seer", 0),
        "witch": request.config.get("witch", 0),
        "hunter": request.config.get("hunter", 0),
        "guard": request.config.get("guard", 0),
        "villager": request.config.get("villager", 0),
    }
    if role_counts["villager"] == 0:
        special_count = sum(
            count
            for role, count in role_counts.items()
            if role != "villager"
        )
        role_counts["villager"] = request.player_count - special_count
    return WerewolfConfig(
        players_count=request.player_count,
        roles=role_counts,
        sheriff_enabled=bool(request.config.get("has_badge", request.config.get("sheriff_enabled", False))),
        wolf_king_enabled=False,
        tie_mode=request.config.get("tie_mode", "no_execute"),
        night_death_last_word=bool(request.config.get("night_death_last_word", False)),
        wolf_discussion_rounds=int(request.config.get("wolf_discussion_rounds", 1)),
    )


def _public_state(engine) -> dict:
    return {
        "simulation_id": engine.simulation.id,
        "status": engine.simulation.status,
        "day": engine.game_state.day_number,
        "phase": engine.game_state.phase,
        "alive_players": engine.game_state.alive_players,
        "dead_players": engine.game_state.dead_players,
        "winner": engine.game_state.winner,
        "game_over": engine.game_state.game_over,
        "config": _public_config(engine),
        "runner": _runner_status(engine),
        "god_phase": getattr(engine, "god_phase", "WAITING_START"),
        "turn": WerewolfTurnController(engine).snapshot(),
        "phase_status": build_phase_status(engine).model_dump(mode="json"),
        "conversation_v5": conversation_v5_snapshot(engine),
        "sheriff": {
            "enabled": engine.config.sheriff_enabled,
            "sheriff_seat": engine.game_state.sheriff_seat,
            "badge_destroyed": engine.game_state.badge_destroyed,
            "candidates": list(engine.game_state.sheriff_candidates),
        },
    }


def _public_seat(seat) -> dict:
    return {
        "id": seat.id,
        "seat_number": seat.seat_number,
        "alive": seat.alive,
        "status": seat.status,
        "ai_model": seat.ai_model,
        "provider": seat.provider,
        "persona": seat.persona,
        "player_type": seat.player_type,
        "presence_status": seat.presence_status,
        "has_owner": seat.owner_user_id is not None,
    }


def _public_config(engine) -> dict:
    return {
        "player_count": engine.config.players_count,
        "roles": engine.config.roles,
        "has_badge": engine.config.sheriff_enabled,
        "has_guard": engine.config.roles.get("guard", 0) > 0,
        "win_rule": engine.config.win_condition,
        "tie_mode": engine.config.tie_mode,
        "night_death_last_word": engine.config.night_death_last_word,
        "wolf_discussion_rounds": engine.config.wolf_discussion_rounds,
    }


def _looks_like_game_config(config: dict[str, Any]) -> bool:
    return any(
        key in config
        for key in (
            "roles",
            "win_rule",
            "has_badge",
            "has_wolf_king",
            "has_guard",
            "has_witch",
            "has_hunter",
            "night_death_last_word",
            "wolf_discussion_rounds",
        )
    )


def _runner_status(engine) -> dict:
    runner = engine.autonomous_runner
    if runner is None:
        return {"runner_status": "idle", "result": None}
    return {
        "runner_status": runner.status,
        "result": runner.result.model_dump(mode="json") if runner.result else None,
    }


def _default_role_counts(player_count: int) -> dict[str, int]:
    wolves = max(1, player_count // 3)
    seer = 1 if player_count >= 6 else 0
    witch = 1 if player_count >= 6 else 0
    hunter = 1 if player_count >= 8 else 0
    villager = player_count - wolves - seer - witch - hunter
    return {
        "werewolf": wolves,
        "seer": seer,
        "witch": witch,
        "hunter": hunter,
        "guard": 0,
        "villager": max(0, villager),
    }


def _assert_god_view_allowed(engine, current_user: User | None) -> None:
    owner_id = getattr(engine, "god_owner_user_id", None)
    if owner_id is None:
        return
    if current_user is None or current_user.id != owner_id:
        raise HTTPException(status_code=403, detail="God view is restricted.")


def _assert_seat_owner(seat, current_user: User) -> None:
    if seat.player_type != "HUMAN":
        raise HTTPException(status_code=400, detail="Seat is not a human seat.")
    if seat.owner_user_id != current_user.id:
        raise HTTPException(status_code=403, detail="You do not own this seat.")


def _player_state(engine, seat, current_user: User) -> dict:
    seat_id = f"seat-{seat.seat_number}"
    information = engine.visible_information_for_seat(seat_id)
    private_chats = []
    service = WerewolfPrivateChatService(engine)
    for chat in service.list_visible_chats(requester_seat=seat.seat_number):
        private_chats.append(chat.model_dump(mode="json"))
    return {
        "simulation_id": engine.simulation.id,
        "user_id": current_user.id,
        "seat": {
            "seat_number": seat.seat_number,
            "alive": seat.alive,
            "ai_model": seat.ai_model,
            "persona": seat.persona,
            "player_type": seat.player_type,
            "presence_status": seat.presence_status,
        },
        "identity": {
            "role": seat.role,
            "abilities": _role_abilities(seat.role),
        },
        "public_state": _public_state(engine),
        "public_conversation": [
            message.model_dump(mode="json")
            for message in WerewolfConversationService(engine).list_messages()
        ],
        "private_information": information.private_information.get(seat_id, []),
        "private_chats": private_chats,
        "pending_turn": (
            WerewolfTurnController(engine).snapshot()
            if getattr(engine, "turn_state", None) is not None
            else None
        ),
    }


def _role_abilities(role: str) -> list[str]:
    abilities = {
        "werewolf": ["kill", "wolf_chat", "vote", "speak"],
        "seer": ["inspect", "vote", "speak"],
        "witch": ["save", "poison", "vote", "speak"],
        "guard": ["protect", "vote", "speak"],
        "hunter": ["shoot", "vote", "speak"],
        "villager": ["vote", "speak"],
    }
    return abilities.get(role, ["vote", "speak"])
