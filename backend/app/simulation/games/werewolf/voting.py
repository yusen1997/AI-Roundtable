import random
from typing import Literal

from pydantic import BaseModel, Field

from app.simulation.games.werewolf.actions import WerewolfAction


Direction = Literal["clockwise", "counter_clockwise"]


class DiscussionOrder(BaseModel):
    start_seat: int = Field(ge=1)
    direction: Direction = "clockwise"
    order: list[int] = Field(default_factory=list)


def build_discussion_order(
    alive_players: list[int],
    *,
    start_seat: int,
    direction: Direction = "clockwise",
) -> DiscussionOrder:
    if not alive_players:
        return DiscussionOrder(start_seat=start_seat, direction=direction, order=[])
    ordered = sorted(alive_players)
    if start_seat not in ordered:
        start_seat = ordered[0]
    start_index = ordered.index(start_seat)
    clockwise = ordered[start_index:] + ordered[:start_index]
    if direction == "clockwise":
        result = clockwise
    else:
        reversed_order = list(reversed(ordered))
        start_index = reversed_order.index(start_seat)
        result = reversed_order[start_index:] + reversed_order[:start_index]
    return DiscussionOrder(
        start_seat=start_seat,
        direction=direction,
        order=result,
    )


class VotingController:
    def __init__(self, engine) -> None:
        self.engine = engine

    def start_vote(
        self,
        *,
        start_seat: int | None = None,
        direction: Direction = "clockwise",
    ) -> DiscussionOrder:
        alive_players = list(self.engine.game_state.alive_players)
        order = build_discussion_order(
            alive_players,
            start_seat=start_seat or (alive_players[0] if alive_players else 1),
            direction=direction,
        )
        self.engine.record_event("VOTE_STARTED", {
            "round_number": self.engine.game_state.day_number,
            "order": order.order,
            "direction": direction,
        })
        return order

    def submit_vote(
        self,
        *,
        seat_number: int,
        target_seat: int,
    ) -> WerewolfAction:
        action = WerewolfAction(
            actor_seat=seat_number,
            action_type="vote",
            target_seat=target_seat,
        )
        self.engine.submit_action(action)
        return action

    def resolve(self) -> int | None:
        executed = self.engine._resolve_pending_votes()
        self.engine.record_event("VOTE_RESULT", {
            "executed_player": executed,
        })
        return executed

    @staticmethod
    def random_tie_choice(tied_targets: list[int]) -> int | None:
        if not tied_targets:
            return None
        return random.choice(tied_targets)
