import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


TurnStatus = Literal[
    "PENDING",
    "RUNNING",
    "COMPLETED",
    "FAILED",
    "TIMED_OUT",
    "SKIPPED",
    "CANCELLED",
]

TERMINAL_TURN_STATUSES = {"COMPLETED", "FAILED", "TIMED_OUT", "SKIPPED", "CANCELLED"}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class WerewolfGenerationTurn(BaseModel):
    turn_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    game_id: str
    seat_id: str
    seat_number: int
    channel_id: str
    action_type: str
    status: TurnStatus = "PENDING"
    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    logical_key: str
    created_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime | None = None
    attempt_count: int = 0
    result: dict | None = None

    @property
    def terminal(self) -> bool:
        return self.status in TERMINAL_TURN_STATUSES


class VoteSession(BaseModel):
    vote_session_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    game_id: str
    round_number: int = 0
    voters: list[int] = Field(default_factory=list)
    votes: dict[int, int | None] = Field(default_factory=dict)
    failures: list[dict] = Field(default_factory=list)
    active: bool = True
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    def record_vote(self, voter_seat: int, target_seat: int | None) -> None:
        self.votes[voter_seat] = target_seat
        self.updated_at = utc_now()

    def counts(self) -> dict[int, int]:
        return dict(Counter(target for target in self.votes.values() if target is not None))


def ensure_scheduling_state(engine: Any) -> None:
    if not hasattr(engine, "generation_turns"):
        engine.generation_turns = {}
    if not hasattr(engine, "generation_turns_by_key"):
        engine.generation_turns_by_key = {}
    if not hasattr(engine, "vote_sessions"):
        engine.vote_sessions = {}
    if not hasattr(engine, "active_vote_session_id"):
        engine.active_vote_session_id = None


def turn_logical_key(
    *,
    game_id: str,
    channel_id: str,
    action_type: str,
    seat_number: int,
    request_id: str,
) -> str:
    return f"{game_id}:{channel_id}:{action_type}:seat:{seat_number}:request:{request_id}"


def start_generation_turn(
    engine: Any,
    *,
    seat: Any,
    channel_id: str,
    action_type: str,
    request_id: str,
) -> tuple[WerewolfGenerationTurn, bool]:
    ensure_scheduling_state(engine)
    logical_key = turn_logical_key(
        game_id=engine.simulation.id,
        channel_id=channel_id,
        action_type=action_type,
        seat_number=seat.seat_number,
        request_id=request_id,
    )
    existing_id = engine.generation_turns_by_key.get(logical_key)
    if existing_id:
        existing = engine.generation_turns[existing_id]
        if existing.terminal or existing.status == "RUNNING":
            return existing, False

    turn = WerewolfGenerationTurn(
        game_id=engine.simulation.id,
        seat_id=seat.id,
        seat_number=seat.seat_number,
        channel_id=channel_id,
        action_type=action_type,
        logical_key=logical_key,
        request_id=request_id,
        status="RUNNING",
        attempt_count=(engine.generation_turns.get(existing_id).attempt_count + 1 if existing_id else 1),
    )
    engine.generation_turns[turn.turn_id] = turn
    engine.generation_turns_by_key[logical_key] = turn.turn_id
    return turn, True


def finish_generation_turn(
    engine: Any,
    turn: WerewolfGenerationTurn,
    *,
    status: TurnStatus,
    result: dict | None = None,
) -> WerewolfGenerationTurn:
    ensure_scheduling_state(engine)
    current = engine.generation_turns.get(turn.turn_id, turn)
    if current.terminal:
        return current
    current.status = status
    current.completed_at = utc_now()
    current.result = result
    engine.generation_turns[current.turn_id] = current
    return current


def build_speaking_order(
    alive_players: list[int],
    *,
    start_seat: int,
    direction: str = "clockwise",
) -> list[int]:
    alive = sorted({int(seat) for seat in alive_players})
    if not alive:
        return []
    reverse = direction in {"counter_clockwise", "counterclockwise"}
    ordered = list(reversed(alive)) if reverse else alive
    if start_seat in ordered:
        start_index = ordered.index(start_seat)
    elif reverse:
        start_index = next((index for index, seat in enumerate(ordered) if seat < start_seat), 0)
    else:
        start_index = next((index for index, seat in enumerate(ordered) if seat > start_seat), 0)
    return ordered[start_index:] + ordered[:start_index]


def can_seat_act(
    engine: Any,
    *,
    seat_number: int,
    action_type: str,
    channel_id: str = "public",
    god_override: bool = False,
) -> tuple[bool, str]:
    try:
        seat = engine.get_seat_by_number(seat_number)
    except Exception:
        return False, "seat_not_found"
    if god_override:
        return True, "god_override"
    if action_type == "last_words":
        return True, "last_words"
    if not seat.alive or seat_number not in getattr(engine.game_state, "alive_players", []):
        return False, "dead_player"
    if action_type in {"vote", "normal_speech", "private_reply", "wolf_chat"}:
        return True, "allowed"
    return True, "allowed"


def start_vote_session(
    engine: Any,
    *,
    voters: list[int],
) -> VoteSession:
    ensure_scheduling_state(engine)
    session = VoteSession(
        game_id=engine.simulation.id,
        round_number=getattr(engine.game_state, "day_number", 0),
        voters=list(voters),
    )
    engine.vote_sessions[session.vote_session_id] = session
    engine.active_vote_session_id = session.vote_session_id
    return session


def get_active_vote_session(engine: Any) -> VoteSession | None:
    ensure_scheduling_state(engine)
    session_id = getattr(engine, "active_vote_session_id", None)
    if not session_id:
        return None
    return engine.vote_sessions.get(session_id)
