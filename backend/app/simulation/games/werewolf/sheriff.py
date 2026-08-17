from collections import Counter
from pydantic import BaseModel, Field

from app.simulation.games.werewolf.actions import WerewolfAction
from app.simulation.games.werewolf.conversation import WerewolfConversationService


class SheriffVoteResolution(BaseModel):
    sheriff_seat: int | None = None
    weighted_counts: dict[int, int] = Field(default_factory=dict)
    tied_candidates: list[int] = Field(default_factory=list)


class SheriffController:
    """Sheriff / badge flow for God-hosted Werewolf games."""

    def __init__(self, engine) -> None:
        self.engine = engine
        self.conversation = WerewolfConversationService(engine)

    def enabled(self) -> bool:
        return bool(self.engine.config.sheriff_enabled)

    def start_signup(self) -> list[int]:
        if not self.enabled():
            self.engine.record_event("SHERIFF_SKIPPED", {"reason": "disabled"})
            return []
        self.engine.god_phase = "SHERIFF_SIGNUP"
        self.engine._set_phase("sheriff_signup")
        self.engine.record_event("SHERIFF_SIGNUP_STARTED", {
            "alive_players": list(self.engine.game_state.alive_players),
        })
        self.conversation.announcement("Sheriff campaign signup begins.")
        return list(self.engine.game_state.alive_players)

    def signup(self, *, seat_number: int, participate: bool) -> WerewolfAction:
        self._ensure_alive(seat_number)
        action = WerewolfAction(
            actor_seat=seat_number,
            action_type="sheriff_signup",
            metadata={"participate": participate},
        )
        candidates = self.engine.game_state.sheriff_candidates
        if participate and seat_number not in candidates:
            candidates.append(seat_number)
            self.conversation.announcement(f"Seat {seat_number} joins the sheriff race.")
        elif not participate and seat_number in candidates:
            candidates.remove(seat_number)
            self.conversation.announcement(f"Seat {seat_number} does not run for sheriff.")
        else:
            self.conversation.announcement(
                f"Seat {seat_number} {'joins' if participate else 'skips'} the sheriff race."
            )
        self.engine.record_event("SHERIFF_SIGNUP", {
            "seat_number": seat_number,
            "participate": participate,
            "candidates": list(candidates),
        })
        return action

    def start_candidate_speech(
        self,
        *,
        start_seat: int | None = None,
        direction: str = "clockwise",
    ) -> list[int]:
        self.engine.god_phase = "SHERIFF_SPEECH"
        self.engine._set_phase("sheriff_speech")
        order = self._ordered_candidates(start_seat=start_seat, direction=direction)
        self.engine.record_event("SHERIFF_SPEECH_STARTED", {
            "order": order,
            "direction": direction,
        })
        self.conversation.announcement(
            "Sheriff candidate speeches begin. Order: "
            + ", ".join(str(seat) for seat in order)
            + "."
        )
        return order

    def record_candidate_speech(self, *, seat_number: int, content: str) -> None:
        if seat_number not in self.engine.game_state.sheriff_candidates:
            raise ValueError("Only sheriff candidates can speak in this phase.")
        self.conversation.player_speech(seat_number=seat_number, content=content)
        self.engine.record_event("SHERIFF_CANDIDATE_SPEECH", {
            "seat_number": seat_number,
            "content": content,
        })

    def withdraw(self, *, seat_number: int) -> WerewolfAction:
        action = WerewolfAction(actor_seat=seat_number, action_type="sheriff_withdraw")
        if seat_number in self.engine.game_state.sheriff_candidates:
            self.engine.game_state.sheriff_candidates.remove(seat_number)
        if seat_number not in self.engine.game_state.sheriff_withdrawn:
            self.engine.game_state.sheriff_withdrawn.append(seat_number)
        self.engine.record_event("SHERIFF_WITHDRAW", {"seat_number": seat_number})
        self.conversation.announcement(f"Seat {seat_number} withdraws from the sheriff race.")
        return action

    def start_vote(self) -> list[int]:
        self.engine.god_phase = "SHERIFF_VOTING"
        self.engine._set_phase("sheriff_voting")
        voters = [
            seat for seat in self.engine.game_state.alive_players
            if seat not in self.engine.game_state.sheriff_candidates
        ]
        self.engine.record_event("SHERIFF_VOTE_STARTED", {
            "candidates": list(self.engine.game_state.sheriff_candidates),
            "voters": voters,
        })
        self.conversation.announcement("Sheriff voting begins.")
        return voters

    def cast_vote(self, *, voter: int, target: int) -> WerewolfAction:
        self._ensure_alive(voter)
        if target not in self.engine.game_state.sheriff_candidates:
            raise ValueError("Sheriff vote target must be an active candidate.")
        if voter in self.engine.game_state.sheriff_candidates:
            raise ValueError("Sheriff candidates cannot vote in the first MVP flow.")
        self.engine.game_state.sheriff_votes[voter] = target
        action = WerewolfAction(
            actor_seat=voter,
            action_type="vote",
            target_seat=target,
            metadata={"vote_type": "sheriff"},
        )
        self.engine.record_event("SHERIFF_VOTE_CAST", {
            "seat_number": voter,
            "target": target,
        })
        return action

    def resolve_vote(self) -> SheriffVoteResolution:
        counts = dict(Counter(self.engine.game_state.sheriff_votes.values()))
        if not counts:
            resolution = SheriffVoteResolution()
        else:
            highest = max(counts.values())
            tied = sorted(target for target, count in counts.items() if count == highest)
            resolution = SheriffVoteResolution(
                sheriff_seat=tied[0] if len(tied) == 1 else None,
                weighted_counts=counts,
                tied_candidates=tied if len(tied) > 1 else [],
            )
        if resolution.sheriff_seat is not None:
            self.engine.game_state.sheriff_seat = resolution.sheriff_seat
            self.engine.game_state.badge_destroyed = False
            self.conversation.announcement(
                f"Seat {resolution.sheriff_seat} is elected sheriff."
            )
        else:
            self.conversation.announcement("No sheriff is elected due to a tie or no votes.")
        self.engine.god_phase = "SHERIFF_RESULT"
        result = resolution.model_dump(mode="json")
        result["votes"] = dict(self.engine.game_state.sheriff_votes)
        self.engine.game_state.sheriff_vote_history.append(result)
        self.engine.record_event("SHERIFF_RESULT", result)
        return resolution

    def decide_badge(self, *, action: str, target: int | None = None) -> None:
        current = self.engine.game_state.sheriff_seat
        if current is None or self.engine.game_state.badge_destroyed:
            raise ValueError("No active sheriff badge.")
        if action == "transfer_badge":
            if target is None:
                raise ValueError("Badge transfer requires a target.")
            self._ensure_alive(target)
            self.engine.game_state.sheriff_seat = target
            self.engine.record_event("SHERIFF_BADGE_TRANSFERRED", {
                "from": current,
                "to": target,
            })
            self.conversation.announcement(f"Seat {current} transfers the badge to Seat {target}.")
        elif action == "destroy_badge":
            self.engine.game_state.sheriff_seat = None
            self.engine.game_state.badge_destroyed = True
            self.engine.record_event("SHERIFF_BADGE_DESTROYED", {"seat_number": current})
            self.conversation.announcement(f"Seat {current} destroys the sheriff badge.")
        else:
            raise ValueError("Unsupported badge decision.")

    def vote_weight_for(self, voter: int) -> int:
        if (
            not self.engine.game_state.badge_destroyed
            and self.engine.game_state.sheriff_seat == voter
        ):
            return self.engine.config.sheriff_vote_weight_sheriff
        return self.engine.config.sheriff_vote_weight_normal

    def _ordered_candidates(
        self,
        *,
        start_seat: int | None,
        direction: str,
    ) -> list[int]:
        candidates = sorted(self.engine.game_state.sheriff_candidates)
        if not candidates:
            return []
        if start_seat not in candidates:
            start_seat = candidates[0]
        if direction == "counter_clockwise":
            ordered = list(reversed(candidates))
        else:
            ordered = candidates
        index = ordered.index(start_seat)
        return ordered[index:] + ordered[:index]

    def _ensure_alive(self, seat_number: int) -> None:
        if seat_number not in self.engine.game_state.alive_players:
            raise ValueError("Seat is not alive.")
