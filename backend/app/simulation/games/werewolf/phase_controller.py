from typing import Literal

from pydantic import BaseModel


GodHostedPhase = Literal[
    "WAITING_START",
    "NIGHT",
    "WOLF_ACTION",
    "SEER_ACTION",
    "WITCH_ACTION",
    "DAY_ANNOUNCEMENT",
    "DISCUSSION",
    "VOTING",
    "EXECUTE",
    "LAST_WORD",
    "SHERIFF_SIGNUP",
    "SHERIFF_SPEECH",
    "SHERIFF_VOTING",
    "SHERIFF_RESULT",
    "SHERIFF_BADGE_DECISION",
    "GAME_END",
]


class GodPhaseTransition(BaseModel):
    previous_phase: GodHostedPhase
    current_phase: GodHostedPhase
    events_count: int


class WerewolfPhaseController:
    """God-confirmed phase controller for hosted play."""

    def __init__(self, engine) -> None:
        self.engine = engine
        if not hasattr(engine, "god_phase"):
            engine.god_phase = "WAITING_START"
        if not hasattr(engine, "last_executed_player"):
            engine.last_executed_player = None

    @property
    def phase(self) -> GodHostedPhase:
        return self.engine.god_phase

    def start(self) -> GodPhaseTransition:
        previous = self.phase
        self.engine.god_phase = "NIGHT"
        self.engine.phase_manager.set_phase("wolf_action")
        self.engine._set_phase("wolf_action")
        self.engine.record_event("GOD_HOSTED_STARTED")
        self.engine.record_event("NIGHT_STARTED", {
            "round_number": self.engine.game_state.day_number,
        })
        self.engine.god_phase = "WOLF_ACTION"
        return self._transition(previous)

    def advance(self) -> GodPhaseTransition:
        previous = self.phase
        if self.phase == "WAITING_START":
            return self.start()
        if self.phase == "WOLF_ACTION":
            self.engine.god_phase = "SEER_ACTION"
            self.engine.phase_manager.set_phase("seer_action")
            self.engine._set_phase("seer_action")
            self.engine.record_event("PHASE_CHANGED", {"phase": "seer_action"})
        elif self.phase == "SEER_ACTION":
            self.engine.god_phase = "WITCH_ACTION"
            self.engine.phase_manager.set_phase("witch_action")
            self.engine._set_phase("witch_action")
            self.engine.record_event("PHASE_CHANGED", {"phase": "witch_action"})
        elif self.phase == "WITCH_ACTION":
            killed = self.engine._resolve_pending_night()
            self.engine.god_phase = "DAY_ANNOUNCEMENT"
            self.engine._set_phase("announce_death")
            self.engine.record_event("DAY_ANNOUNCEMENT", {
                "dead_players": killed,
            })
        elif self.phase == "DAY_ANNOUNCEMENT":
            if (
                self.engine.config.sheriff_enabled
                and self.engine.game_state.day_number == 1
                and self.engine.game_state.sheriff_seat is None
                and not self.engine.game_state.badge_destroyed
            ):
                self.engine.god_phase = "SHERIFF_SIGNUP"
                self.engine._set_phase("sheriff_signup")
                self.engine.record_event("SHERIFF_SIGNUP_STARTED", {
                    "alive_players": list(self.engine.game_state.alive_players),
                })
                return self._transition(previous)
            self.engine.god_phase = "DISCUSSION"
            self.engine.phase_manager.set_phase("discussion")
            self.engine._set_phase("discussion")
            self.engine.record_event("DISCUSSION_STARTED")
        elif self.phase == "SHERIFF_SIGNUP":
            self.engine.god_phase = "SHERIFF_SPEECH"
            self.engine._set_phase("sheriff_speech")
            self.engine.record_event("SHERIFF_SPEECH_STARTED", {
                "candidates": list(self.engine.game_state.sheriff_candidates),
            })
        elif self.phase == "SHERIFF_SPEECH":
            self.engine.god_phase = "SHERIFF_VOTING"
            self.engine._set_phase("sheriff_voting")
            self.engine.record_event("SHERIFF_VOTE_STARTED", {
                "candidates": list(self.engine.game_state.sheriff_candidates),
            })
        elif self.phase == "SHERIFF_VOTING":
            self.engine.god_phase = "SHERIFF_RESULT"
            self.engine._set_phase("sheriff_result")
            self.engine.record_event("SHERIFF_RESULT_READY")
        elif self.phase == "SHERIFF_RESULT":
            self.engine.god_phase = "DISCUSSION"
            self.engine.phase_manager.set_phase("discussion")
            self.engine._set_phase("discussion")
            self.engine.record_event("DISCUSSION_STARTED")
        elif self.phase == "SHERIFF_BADGE_DECISION":
            self.engine.god_phase = "LAST_WORD"
            self.engine.record_event("LAST_WORD_STARTED", {
                "seat_number": self.engine.last_executed_player,
            })
        elif self.phase == "DISCUSSION":
            self.engine.god_phase = "VOTING"
            self.engine.phase_manager.set_phase("voting")
            self.engine._set_phase("voting")
            self.engine.record_event("VOTE_STARTED", {
                "round_number": self.engine.game_state.day_number,
            })
        elif self.phase == "VOTING":
            executed = self.engine._resolve_pending_votes()
            self.engine.last_executed_player = executed
            self.engine.god_phase = "EXECUTE"
            self.engine._set_phase("execute_player")
            self.engine.record_event("EXECUTE_RESOLVED", {
                "executed_player": executed,
            })
        elif self.phase == "EXECUTE":
            executed = self.engine.last_executed_player
            if (
                executed is not None
                and self.engine.game_state.sheriff_seat == executed
                and not self.engine.game_state.badge_destroyed
            ):
                self.engine.god_phase = "SHERIFF_BADGE_DECISION"
                self.engine.record_event("SHERIFF_BADGE_DECISION_STARTED", {
                    "seat_number": executed,
                })
            elif executed is not None:
                self.engine.god_phase = "LAST_WORD"
                self.engine.record_event("LAST_WORD_STARTED", {
                    "seat_number": executed,
                })
            elif self.engine.game_state.game_over:
                self.engine.god_phase = "GAME_END"
                self.engine.record_event("GOD_HOSTED_GAME_END")
            else:
                self._next_night()
        elif self.phase == "LAST_WORD":
            if self.engine.game_state.game_over:
                self.engine.god_phase = "GAME_END"
                self.engine.record_event("GOD_HOSTED_GAME_END")
            else:
                self._next_night()
        elif self.phase == "GAME_END":
            self.engine.record_event("GOD_HOSTED_ALREADY_ENDED")
        else:
            self.engine.god_phase = "WAITING_START"
        return self._transition(previous)

    def _next_night(self) -> None:
        self.engine.start_night()
        self.engine.god_phase = "WOLF_ACTION"

    def _transition(self, previous: GodHostedPhase) -> GodPhaseTransition:
        return GodPhaseTransition(
            previous_phase=previous,
            current_phase=self.phase,
            events_count=len(self.engine.game_state.event_history),
        )
