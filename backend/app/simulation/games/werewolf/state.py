from pydantic import BaseModel, Field

from app.simulation.games.werewolf.actions import WerewolfAction
from app.simulation.models import SimulationEvent


class WerewolfState(BaseModel):
    game_id: str = Field(min_length=1)
    day_number: int = Field(default=0, ge=0)
    phase: str = Field(default="setup", min_length=1)
    alive_players: list[int] = Field(default_factory=list)
    dead_players: list[int] = Field(default_factory=list)
    roles: dict[int, str] = Field(default_factory=dict)
    night_actions: list[WerewolfAction] = Field(default_factory=list)
    votes: dict[int, int] = Field(default_factory=dict)
    executed_players: list[int] = Field(default_factory=list)
    vote_history: list[dict] = Field(default_factory=list)
    death_order: list[dict] = Field(default_factory=list)
    last_words: dict[int, str] = Field(default_factory=dict)
    last_night_deaths: list[int] = Field(default_factory=list)
    hunter_pending_seat: int | None = None
    guard_protected_seat: int | None = None
    guard_last_protected_seat: int | None = None
    sheriff_candidates: list[int] = Field(default_factory=list)
    sheriff_withdrawn: list[int] = Field(default_factory=list)
    sheriff_votes: dict[int, int] = Field(default_factory=dict)
    sheriff_seat: int | None = None
    badge_destroyed: bool = False
    sheriff_vote_history: list[dict] = Field(default_factory=list)
    winner: str | None = None
    game_over: bool = False
    event_history: list[SimulationEvent] = Field(default_factory=list)

    def add_event(
        self,
        event_type: str,
        payload: dict | None = None,
    ) -> SimulationEvent:
        event = SimulationEvent(
            simulation_id=self.game_id,
            event_type=event_type,
            payload=payload or {},
        )
        self.event_history.append(event)
        return event

    def set_phase(self, phase: str) -> None:
        self.phase = phase
        self.add_event("phase_changed", {"phase": phase})

    def initialize_players(self, players: list[int]) -> None:
        self.alive_players = list(players)
        self.dead_players = []
        self.add_event("players_initialized", {"players": list(players)})

    def assign_role(self, seat: int, role_id: str) -> None:
        self.roles[seat] = role_id
        self.add_event("role_assigned", {"seat": seat, "role": role_id})

    def record_night_action(self, action: WerewolfAction) -> None:
        self.night_actions.append(action)
        self.add_event(
            action.action_type,
            {
                "actor": action.actor_seat,
                "target": action.target_seat,
                **action.metadata,
            },
        )

    def record_vote(self, action: WerewolfAction) -> None:
        if action.target_seat is None:
            return
        self.votes[action.actor_seat] = action.target_seat
        self.add_event(
            "vote",
            {"seat": action.actor_seat, "target": action.target_seat},
        )

    def kill_player(self, seat: int, *, reason: str) -> None:
        if seat in self.alive_players:
            self.alive_players.remove(seat)
        if seat not in self.dead_players:
            self.dead_players.append(seat)
        self.add_event("player_dead", {"seat": seat, "reason": reason})

    def execute_player(self, seat: int) -> None:
        if seat not in self.executed_players:
            self.executed_players.append(seat)
        self.kill_player(seat, reason="executed")

    def set_winner(self, winner: str) -> None:
        self.winner = winner
        self.game_over = True
        self.add_event("game_ended", {"winner": winner})

    def reset_night(self) -> None:
        self.night_actions = []
        self.guard_protected_seat = None
        self.add_event("night_actions_reset")

    def reset_votes(self) -> None:
        self.votes = {}
        self.add_event("votes_reset")
