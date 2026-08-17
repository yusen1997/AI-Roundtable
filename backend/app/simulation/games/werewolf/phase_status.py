from typing import Any

from pydantic import BaseModel, Field


class PhaseProgressItem(BaseModel):
    phase: str
    label: str
    status: str = "pending"


class WerewolfPhaseStatus(BaseModel):
    day_number: int
    time_period: str
    phase: str
    phase_display_name: str
    current_actor: int | None = Field(default=None, ge=1)
    current_actor_name: str | None = None
    current_role: str | None = None
    next_phase: str | None = None
    next_phase_display_name: str | None = None
    progress: list[PhaseProgressItem] = Field(default_factory=list)
    god_hint: str = ""


PHASE_ALIASES = {
    "wolf_action": "WOLF_KILL",
    "wolf_discussion": "WOLF_DISCUSSION",
    "wolf_kill": "WOLF_KILL",
    "seer_action": "SEER_ACTION",
    "witch_action": "WITCH_ACTION",
    "announce_death": "DAY_ANNOUNCEMENT",
    "discussion": "DISCUSSION",
    "voting": "VOTING",
    "execute_player": "EXECUTION",
    "last_word": "LAST_WORD",
    "game_end": "GAME_END",
    "SHERIFF_SIGNUP": "SHERIFF_SIGNUP",
    "SHERIFF_SPEECH": "SHERIFF_SPEECH",
    "SHERIFF_VOTING": "SHERIFF_VOTING",
    "SHERIFF_RESULT": "SHERIFF_RESULT",
    "SHERIFF_BADGE_DECISION": "SHERIFF_BADGE_DECISION",
}


PHASE_DISPLAY = {
    "WAITING_START": "Ready / 准备开始",
    "WOLF_DISCUSSION": "Wolf Discussion / 狼人讨论",
    "WOLF_KILL": "Wolf Kill Decision / 狼人确认击杀",
    "SEER_ACTION": "Seer Action / 预言家行动",
    "WITCH_ACTION": "Witch Action / 女巫行动",
    "DAY_ANNOUNCEMENT": "Day Announcement / 天亮公布",
    "SHERIFF_SIGNUP": "Sheriff Signup / 警长竞选报名",
    "SHERIFF_SPEECH": "Sheriff Speech / 警长竞选发言",
    "SHERIFF_VOTING": "Sheriff Vote / 警长投票",
    "SHERIFF_RESULT": "Sheriff Result / 警长结果",
    "DISCUSSION": "Public Discussion / 公开发言",
    "VOTING": "Voting / 放逐投票",
    "EXECUTION": "Execution / 放逐结算",
    "LAST_WORD": "Last Word / 遗言",
    "GAME_END": "Game End / 游戏结束",
}


PHASE_HINTS = {
    "WOLF_DISCUSSION": "Let the wolves discuss naturally before choosing a target. / 狼人先自然讨论今晚目标。",
    "WOLF_KILL": "Confirm the wolf team's final kill target. / 确认狼人团队最终击杀目标。",
    "SEER_ACTION": "Let the Seer choose an inspection target privately. / 让预言家私下选择查验目标。",
    "WITCH_ACTION": "Let the Witch decide whether to save, poison, or pass. / 让女巫决定救人、毒人或不开药。",
    "DAY_ANNOUNCEMENT": "Announce last night's public result only. / 只公布昨夜公开结果。",
    "DISCUSSION": "Let the next alive player speak in the public hall. / 让下一位存活玩家公开发言。",
    "VOTING": "Collect votes from alive players. / 收集存活玩家投票。",
    "EXECUTION": "Resolve the vote and announce the execution result. / 结算投票并公布放逐结果。",
    "LAST_WORD": "Let the eliminated player give a final public speech. / 让出局玩家发表遗言。",
    "GAME_END": "The game has ended. / 游戏已结束。",
}


NIGHT_PROGRESS = [
    ("WOLF_DISCUSSION", "Wolf discussion / 狼人讨论"),
    ("WOLF_KILL", "Wolf kill / 狼人击杀"),
    ("SEER_ACTION", "Seer inspection / 预言家查验"),
    ("WITCH_ACTION", "Witch action / 女巫行动"),
    ("DAY_ANNOUNCEMENT", "Day breaks / 天亮"),
]


DAY_PROGRESS = [
    ("DAY_ANNOUNCEMENT", "Announce deaths / 公布昨夜结果"),
    ("SHERIFF_SIGNUP", "Sheriff flow / 警长流程"),
    ("DISCUSSION", "Public speeches / 公开发言"),
    ("VOTING", "Vote / 投票"),
    ("EXECUTION", "Execution / 放逐"),
    ("LAST_WORD", "Last word / 遗言"),
    ("WOLF_DISCUSSION", "Night begins / 入夜"),
]


def canonical_phase(phase: str | None) -> str:
    if not phase:
        return "WAITING_START"
    return PHASE_ALIASES.get(phase, PHASE_ALIASES.get(phase.upper(), phase.upper()))


def get_next_phase_preview(engine: Any) -> tuple[str | None, str | None]:
    if engine.game_state.game_over:
        return None, None

    phase = canonical_phase(engine.game_state.phase)
    next_phase: str | None
    if phase == "WAITING_START":
        next_phase = "WOLF_DISCUSSION"
    elif phase == "WOLF_DISCUSSION":
        next_phase = "WOLF_KILL"
    elif phase == "WOLF_KILL":
        next_phase = "SEER_ACTION" if _has_alive_role(engine, "seer") else (
            "WITCH_ACTION" if _has_alive_role(engine, "witch") else "DAY_ANNOUNCEMENT"
        )
    elif phase == "SEER_ACTION":
        next_phase = "WITCH_ACTION" if _has_alive_role(engine, "witch") else "DAY_ANNOUNCEMENT"
    elif phase == "WITCH_ACTION":
        next_phase = "DAY_ANNOUNCEMENT"
    elif phase == "DAY_ANNOUNCEMENT":
        if (
            engine.game_state.day_number == 1
            and engine.config.sheriff_enabled
            and engine.game_state.sheriff_seat is None
            and not engine.game_state.badge_destroyed
        ):
            next_phase = "SHERIFF_SIGNUP"
        else:
            next_phase = "DISCUSSION"
    elif phase == "SHERIFF_SIGNUP":
        next_phase = "SHERIFF_SPEECH"
    elif phase == "SHERIFF_SPEECH":
        next_phase = "SHERIFF_VOTING"
    elif phase == "SHERIFF_VOTING":
        next_phase = "SHERIFF_RESULT"
    elif phase == "SHERIFF_RESULT":
        next_phase = "DISCUSSION"
    elif phase == "DISCUSSION":
        next_phase = "VOTING"
    elif phase == "VOTING":
        next_phase = "EXECUTION"
    elif phase == "EXECUTION":
        next_phase = "LAST_WORD" if _needs_last_word(engine) else "WOLF_DISCUSSION"
    elif phase == "LAST_WORD":
        next_phase = "WOLF_DISCUSSION"
    else:
        next_phase = None
    return next_phase, PHASE_DISPLAY.get(next_phase) if next_phase else None


def build_phase_status(engine: Any) -> WerewolfPhaseStatus:
    phase = canonical_phase(engine.game_state.phase)
    next_phase, next_label = get_next_phase_preview(engine)
    current_actor = _current_actor(engine)
    current_role = None
    current_actor_name = None
    if current_actor is not None:
        try:
            seat = engine.get_seat_by_number(current_actor)
            current_role = seat.role
            current_actor_name = _seat_name(seat)
        except ValueError:
            pass

    time_period = "night" if phase in {
        "WOLF_DISCUSSION", "WOLF_KILL", "SEER_ACTION", "WITCH_ACTION"
    } else "day"

    return WerewolfPhaseStatus(
        day_number=engine.game_state.day_number or 1,
        time_period=time_period,
        phase=phase,
        phase_display_name=PHASE_DISPLAY.get(phase, phase),
        current_actor=current_actor,
        current_actor_name=current_actor_name,
        current_role=current_role,
        next_phase=next_phase,
        next_phase_display_name=next_label,
        progress=_build_progress(time_period, phase),
        god_hint=PHASE_HINTS.get(phase, "Host the table through conversation. / 用对话主持当前流程。"),
    )


def _build_progress(time_period: str, current_phase: str) -> list[PhaseProgressItem]:
    steps = NIGHT_PROGRESS if time_period == "night" else DAY_PROGRESS
    phase_index = next(
        (index for index, (phase, _) in enumerate(steps) if phase == current_phase),
        -1,
    )
    progress = []
    for index, (phase, label) in enumerate(steps):
        if phase_index == -1:
            status = "pending"
        elif index < phase_index:
            status = "completed"
        elif index == phase_index:
            status = "current"
        else:
            status = "pending"
        progress.append(PhaseProgressItem(phase=phase, label=label, status=status))
    return progress


def _current_actor(engine: Any) -> int | None:
    turn_state = getattr(engine, "turn_state", None)
    if turn_state is not None and turn_state.current_seat is not None:
        return turn_state.current_seat
    return getattr(engine, "current_actor", None)


def _seat_name(seat: Any) -> str:
    model = seat.ai_model or seat.provider or "AI"
    return f"Seat {seat.seat_number} · {model}"


def _has_alive_role(engine: Any, role_id: str) -> bool:
    return any(
        seat.alive and engine.game_state.roles.get(seat.seat_number) == role_id
        for seat in engine.seats
    )


def _needs_last_word(engine: Any) -> bool:
    if engine.game_state.hunter_pending_seat is not None:
        return True
    if not engine.game_state.executed_players:
        return False
    last_executed = engine.game_state.executed_players[-1]
    return last_executed not in engine.game_state.last_words
