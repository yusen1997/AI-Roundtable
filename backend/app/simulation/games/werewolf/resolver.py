from collections import Counter
from dataclasses import dataclass
import random
from typing import Literal

from app.simulation.games.werewolf.actions import WerewolfAction
from app.simulation.games.werewolf.state import WerewolfState


TieMode = Literal["random", "no_execute"]


@dataclass
class NightResolution:
    killed_players: list[int]
    wolf_target: int | None = None
    saved_player: int | None = None
    poisoned_player: int | None = None
    protected_player: int | None = None


@dataclass
class VoteResolution:
    executed_player: int | None
    vote_counts: dict[int, int]
    tied_targets: list[int]


class WerewolfRuleResolver:
    def __init__(
        self,
        *,
        tie_mode: TieMode = "no_execute",
        witch_can_self_save: bool = True,
    ) -> None:
        self.tie_mode = tie_mode
        self.witch_can_self_save = witch_can_self_save

    def resolve_night(
        self,
        actions: list[WerewolfAction],
    ) -> NightResolution:
        wolf_target = self._most_common_target(
            action for action in actions if action.action_type == "kill"
        )
        saved_player = self._latest_target(
            action for action in actions if action.action_type == "save"
        )
        poisoned_player = self._latest_target(
            action for action in actions if action.action_type == "poison"
        )
        protected_player = self._latest_target(
            action for action in actions if action.action_type == "protect"
        )

        killed_players: list[int] = []
        if (
            wolf_target is not None
            and wolf_target != saved_player
            and wolf_target != protected_player
        ):
            killed_players.append(wolf_target)
        if poisoned_player is not None and poisoned_player not in killed_players:
            killed_players.append(poisoned_player)

        return NightResolution(
            killed_players=killed_players,
            wolf_target=wolf_target,
            saved_player=saved_player,
            poisoned_player=poisoned_player,
            protected_player=protected_player,
        )

    def resolve_votes(
        self,
        actions: list[WerewolfAction],
    ) -> VoteResolution:
        targets = [
            action.target_seat
            for action in actions
            if action.action_type == "vote" and action.target_seat is not None
        ]
        vote_counts = dict(Counter(targets))
        if not vote_counts:
            return VoteResolution(None, {}, [])

        highest_count = max(vote_counts.values())
        tied_targets = sorted(
            target for target, count in vote_counts.items() if count == highest_count
        )
        if len(tied_targets) > 1:
            if self.tie_mode == "no_execute":
                return VoteResolution(None, vote_counts, tied_targets)
            return VoteResolution(random.choice(tied_targets), vote_counts, tied_targets)
        return VoteResolution(tied_targets[0], vote_counts, tied_targets)

    def check_win(self, state: WerewolfState) -> dict[str, str] | None:
        alive_wolves = [
            seat for seat in state.alive_players if state.roles.get(seat) == "werewolf"
        ]
        alive_villagers = [
            seat for seat in state.alive_players if state.roles.get(seat) != "werewolf"
        ]
        if not alive_wolves:
            return {"winner": "villager"}
        if len(alive_wolves) >= len(alive_villagers):
            return {"winner": "wolf"}
        return None

    @staticmethod
    def _most_common_target(actions) -> int | None:
        targets = [
            action.target_seat
            for action in actions
            if action.target_seat is not None
        ]
        if not targets:
            return None
        counts = Counter(targets)
        highest_count = max(counts.values())
        tied_targets = [
            target for target, count in counts.items() if count == highest_count
        ]
        return random.choice(tied_targets)

    @staticmethod
    def _latest_target(actions) -> int | None:
        target = None
        for action in actions:
            if action.target_seat is not None:
                target = action.target_seat
        return target
