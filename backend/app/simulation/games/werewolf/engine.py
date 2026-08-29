import uuid
from collections.abc import Iterable

from app.simulation.games.werewolf.actions import WerewolfAction
from app.simulation.games.werewolf.channel_membership import ensure_channel_membership
from app.simulation.games.werewolf.agent import WerewolfAgent, WerewolfAgentInput
from app.simulation.games.werewolf.memory import WerewolfMemoryStore
from app.simulation.games.werewolf.phases import PhaseManager
from app.simulation.games.werewolf.private_chat import WerewolfPrivateChat
from app.simulation.games.werewolf.resolver import WerewolfRuleResolver
from app.simulation.games.werewolf.roles import WEREWOLF_ROLE_DEFINITIONS, get_werewolf_role
from app.simulation.games.werewolf.rules import WerewolfConfig
from app.simulation.games.werewolf.sheriff import SheriffController
from app.simulation.games.werewolf.state import WerewolfState
from app.simulation.models import (
    InformationContext,
    Simulation,
    SimulationEvent,
    SimulationSeat,
    SimulationState,
)


class WerewolfEngine:
    """Playable Werewolf v1 engine kept inside the Werewolf plugin boundary."""

    def __init__(
        self,
        config: WerewolfConfig,
        *,
        simulation_id: str | None = None,
        name: str = "Werewolf",
    ) -> None:
        self.config = config
        self.simulation = Simulation(
            id=simulation_id or str(uuid.uuid4()),
            simulation_type="werewolf",
            name=name,
        )
        self.state = SimulationState(current_phase="setup")
        self.game_state = WerewolfState(game_id=self.simulation.id)
        self.phase_manager = PhaseManager()
        self.resolver = WerewolfRuleResolver(
            tie_mode=config.tie_mode,
            witch_can_self_save=config.witch_can_self_save,
        )
        self.seats: list[SimulationSeat] = []
        self.events: list[SimulationEvent] = self.game_state.event_history
        self.pending_actions: list[WerewolfAction] = []
        self.private_chats: dict[str, WerewolfPrivateChat] = {}
        self.memory_store = WerewolfMemoryStore()
        self.autonomous_runner = None

    @classmethod
    def classic_9_player(cls) -> "WerewolfEngine":
        return cls(WerewolfConfig.classic_9_player(), name="Classic 9 Player Werewolf")

    def initialize(
        self,
        players: list[dict] | None = None,
        config: WerewolfConfig | None = None,
    ) -> "WerewolfEngine":
        if config is not None:
            self.config = config
            self.resolver = WerewolfRuleResolver(
                tie_mode=config.tie_mode,
                witch_can_self_save=config.witch_can_self_save,
            )
        self.create_seats(players=players)
        self.assign_roles()
        ensure_channel_membership(self)
        self.memory_store.initialize_for_engine(self)
        self.simulation.status = "running"
        self.record_event("GAME_STARTED", {
            "players_count": self.config.players_count,
            "roles": self.config.roles,
            "sheriff_enabled": self.config.sheriff_enabled,
            "guard_enabled": self.config.roles.get("guard", 0) > 0,
        })
        self.start_night()
        return self

    def initialize_game(self) -> "WerewolfEngine":
        return self.initialize()

    def create_seats(
        self,
        players: list[dict] | None = None,
    ) -> list[SimulationSeat]:
        if self.seats:
            return self.seats

        for seat_number in range(1, self.config.players_count + 1):
            player = players[seat_number - 1] if players and seat_number <= len(players) else {}
            self.seats.append(SimulationSeat(
                id=f"seat-{seat_number}",
                simulation_id=self.simulation.id,
                seat_number=seat_number,
                ai_model=player.get("ai_model", player.get("model", "")),
                provider=player.get("provider", ""),
                persona=player.get("persona", "analyst"),
                role=player.get("role", player.get("roleId", "participant")),
                status="assigned",
                player_type=player.get("player_type", player.get("playerType", "AI")),
                owner_user_id=player.get("owner_user_id", player.get("ownerUserId")),
                presence_status=player.get("presence_status", "offline"),
            ))
        self.game_state.initialize_players([seat.seat_number for seat in self.seats])
        return self.seats

    def assign_roles(self) -> list[SimulationSeat]:
        if not self.seats:
            self.create_seats()
        manual_role_ids = [
            seat.role for seat in self.seats
            if seat.role in WEREWOLF_ROLE_DEFINITIONS
        ]
        role_ids = (
            [seat.role for seat in self.seats]
            if len(manual_role_ids) == len(self.seats)
            else self.config.expanded_role_ids()
        )
        if len(role_ids) != len(self.seats):
            raise ValueError("Role count must match seat count.")

        wolf_seats = [
            seat.seat_number
            for seat, role_id in zip(self.seats, role_ids, strict=True)
            if role_id == "werewolf"
        ]
        for seat, role_id in zip(self.seats, role_ids, strict=True):
            role = get_werewolf_role(role_id)
            seat.role = role.role_id
            self.game_state.roles[seat.seat_number] = role.role_id
            private_information = [
                f"Your role is {role.name}.",
                f"Your team is {role.team}.",
            ]
            if role.role_id == "werewolf":
                private_information.append(
                    "Wolf team seats: "
                    + ", ".join(str(seat_number) for seat_number in wolf_seats)
                )
            self.state.information.private_information[seat.id] = private_information
            self.record_event("ROLE_ASSIGNED", {
                "seat_id": seat.id,
                "seat_number": seat.seat_number,
                "role_id": role.role_id,
            })
        self.memory_store.initialize_for_engine(self)
        return self.seats

    def start_night(self) -> SimulationState:
        self.game_state.day_number += 1
        self.game_state.night_actions = []
        self.game_state.guard_protected_seat = None
        phase = self.phase_manager.set_phase("wolf_action")
        self._set_phase(phase.phase_id)
        self.record_event("NIGHT_STARTED", {
            "round_number": self.game_state.day_number,
        })
        return self.state

    def run_night(
        self,
        actions: Iterable[WerewolfAction | dict],
    ) -> list[int]:
        self.start_night()
        normalized_actions = [self._coerce_action(action) for action in actions]

        for phase_id in ("wolf_action", "seer_action", "witch_action", "guard_action"):
            phase = self.phase_manager.set_phase(phase_id)
            self._set_phase(phase.phase_id)
            for action in normalized_actions:
                if action.action_type in phase.available_actions:
                    self.game_state.night_actions.append(action)
                    self.record_event(
                        self._event_type_for_action(action),
                        {"actor": action.actor_seat, "target": action.target_seat},
                    )

        self._set_phase("resolve_night")
        resolution = self.resolver.resolve_night(self.game_state.night_actions)
        self._record_inspection_results(self.game_state.night_actions)
        self.game_state.guard_protected_seat = resolution.protected_player
        if resolution.protected_player is not None:
            self.game_state.guard_last_protected_seat = resolution.protected_player
        self.game_state.last_night_deaths = list(resolution.killed_players)
        for seat_number in resolution.killed_players:
            self._mark_dead(seat_number, reason="night")
        self.record_event("NIGHT_RESOLVED", {
            "wolf_target": resolution.wolf_target,
            "saved_player": resolution.saved_player,
            "poisoned_player": resolution.poisoned_player,
            "protected_player": resolution.protected_player,
            "killed_players": resolution.killed_players,
        })
        self.check_win()
        return resolution.killed_players

    def run_day(
        self,
        vote_actions: Iterable[WerewolfAction | dict],
        *,
        discussion_events: list[str] | None = None,
    ) -> int | None:
        self._set_phase("announce_death")
        self.record_event("ANNOUNCE_DEATH", {"dead_players": self.game_state.dead_players})

        self._set_phase("discussion")
        for content in discussion_events or []:
            self.record_event("PLAYER_SPEECH", {"content": content})

        self._set_phase("voting")
        self.record_event("VOTE_STARTED", {"round_number": self.game_state.day_number})
        normalized_votes = [self._coerce_action(action) for action in vote_actions]
        for action in normalized_votes:
            if action.action_type != "vote" or action.target_seat is None:
                continue
            self.game_state.votes[action.actor_seat] = action.target_seat
            self.record_event("vote", {
                "seat": action.actor_seat,
                "target": action.target_seat,
            })

        resolution = self._resolve_vote_actions(normalized_votes)
        vote_record = {
            "round_number": self.game_state.day_number,
            "votes": dict(self.game_state.votes),
            "vote_counts": resolution.vote_counts,
            "tied_targets": resolution.tied_targets,
            "executed_player": resolution.executed_player,
        }
        self.game_state.vote_history.append(vote_record)
        self.record_event("VOTE_RESOLVED", {
            "vote_counts": resolution.vote_counts,
            "tied_targets": resolution.tied_targets,
            "executed_player": resolution.executed_player,
        })

        self._set_phase("execute_player")
        if resolution.executed_player is not None:
            self._execute(resolution.executed_player)
        else:
            self.record_event("NO_PLAYER_EXECUTED")
        self.check_win()
        return resolution.executed_player

    async def run_night_with_agents(
        self,
        agents_by_seat: dict[int, WerewolfAgent],
    ) -> list[WerewolfAction]:
        """Collect night actions through WerewolfAgent interfaces.

        Tests can pass fake agents; production can pass LLMWerewolfAgent instances.
        The engine stays provider-agnostic.
        """

        generated_actions: list[WerewolfAction] = []
        for seat in self.seats:
            if not seat.alive or seat.seat_number not in agents_by_seat:
                continue
            role = self.game_state.roles.get(seat.seat_number)
            if not self._role_acts_at_night(role):
                continue
            agent_input = self.agent_input_for_seat(seat.id)
            action = await agents_by_seat[seat.seat_number].decide(agent_input)
            werewolf_action = action.to_werewolf_action(seat.seat_number)
            self.submit_action(werewolf_action)
            generated_actions.append(werewolf_action)
        return generated_actions

    async def run_voting_with_agents(
        self,
        agents_by_seat: dict[int, WerewolfAgent],
    ) -> list[WerewolfAction]:
        generated_votes: list[WerewolfAction] = []
        self._set_phase("voting")
        self.record_event("VOTE_STARTED", {"round_number": self.game_state.day_number})
        for seat in self.seats:
            if not seat.alive or seat.seat_number not in agents_by_seat:
                continue
            agent_input = self.agent_input_for_seat(seat.id)
            action = await agents_by_seat[seat.seat_number].decide(agent_input)
            vote = action.to_werewolf_action(seat.seat_number)
            if vote.action_type == "vote":
                self.submit_action(vote)
                generated_votes.append(vote)
        return generated_votes

    def record_player_speech(
        self,
        *,
        seat_number: int,
        content: str,
    ) -> SimulationEvent:
        return self.record_event("PLAYER_SPEECH", {
            "seat_number": seat_number,
            "content": content,
            "round_number": self.game_state.day_number,
        })

    def submit_action(
        self,
        action: WerewolfAction | dict,
    ) -> WerewolfAction:
        normalized = self._coerce_action(action)
        self.pending_actions.append(normalized)
        self.record_event("ACTION_SUBMITTED", {
            "actor": normalized.actor_seat,
            "action": normalized.action_type,
            "target": normalized.target_seat,
        })
        return normalized

    def advance(self) -> list[SimulationEvent]:
        start_index = len(self.game_state.event_history)
        phase = self.game_state.phase

        if phase == "setup":
            self.initialize()
        elif phase == "wolf_action":
            self.phase_manager.set_phase("seer_action")
            self._set_phase("seer_action")
            self.record_event("PHASE_CHANGED", {"phase": "seer_action"})
        elif phase == "seer_action":
            self.phase_manager.set_phase("witch_action")
            self._set_phase("witch_action")
            self.record_event("PHASE_CHANGED", {"phase": "witch_action"})
        elif phase == "witch_action":
            if self._has_guard():
                self.phase_manager.set_phase("guard_action")
                self._set_phase("guard_action")
                self.record_event("PHASE_CHANGED", {"phase": "guard_action"})
            else:
                self._resolve_pending_night()
                self._set_phase("announce_death")
                self.record_event("DAY_STARTED", {
                    "round_number": self.game_state.day_number,
                })
        elif phase == "guard_action":
            self._resolve_pending_night()
            self._set_phase("announce_death")
            self.record_event("DAY_STARTED", {
                "round_number": self.game_state.day_number,
            })
        elif phase == "announce_death":
            self._set_phase("discussion")
            self.record_event("PHASE_CHANGED", {"phase": "discussion"})
        elif phase == "discussion":
            self._set_phase("voting")
            self.record_event("VOTE_STARTED", {
                "round_number": self.game_state.day_number,
            })
        elif phase == "voting":
            self._resolve_pending_votes()
            self._set_phase("execute_player")
        elif phase == "execute_player":
            if not self.game_state.game_over:
                self.start_night()
        else:
            self.advance_phase()

        return self.game_state.event_history[start_index:]

    def run_round(
        self,
        *,
        night_actions: Iterable[WerewolfAction | dict],
        vote_actions: Iterable[WerewolfAction | dict],
        discussion_events: list[str] | None = None,
    ) -> None:
        self.run_night(night_actions)
        if not self.game_state.game_over:
            self.run_day(vote_actions, discussion_events=discussion_events)
        if not self.game_state.game_over:
            self.start_night()

    def advance_phase(self) -> SimulationState:
        phase = self.phase_manager.advance()
        if phase.phase_id == "guard_action" and not self._has_guard():
            phase = self.phase_manager.advance()
        self._set_phase(phase.phase_id)
        if phase.phase_id == "voting":
            self.record_event("VOTE_STARTED", {"round_number": self.game_state.day_number})
        else:
            self.record_event("PHASE_CHANGED", {
                "phase": phase.phase_id,
                "phase_group": phase.phase_group,
            })
        return self.state

    def kill_player(self, seat_number: int) -> SimulationSeat:
        return self._mark_dead(seat_number, reason="manual")

    def execute_player(self, seat_number: int) -> SimulationSeat:
        return self._execute(seat_number)

    def check_win(self) -> dict[str, str] | None:
        result = self.resolver.check_win(self.game_state)
        if result is not None and not self.game_state.game_over:
            self.game_state.winner = result["winner"]
            self.game_state.game_over = True
            self.end_game(result["winner"])
        return result

    def end_game(self, winning_team: str) -> Simulation:
        self.simulation.status = "completed"
        self.game_state.winner = winning_team
        self.game_state.game_over = True
        self.record_event("GAME_ENDED", {"winning_team": winning_team})
        return self.simulation

    def visible_information_for_seat(self, seat_id: str) -> InformationContext:
        seat = self.get_seat_by_id(seat_id)
        public_information = [
            *self.state.information.public_information,
            f"Current phase: {self.game_state.phase}",
            f"Alive players: {self.game_state.alive_players}",
            f"Dead players: {self.game_state.dead_players}",
        ]
        private_information = {
            seat_id: list(self.state.information.private_information.get(seat_id, []))
        }
        if seat.role == "werewolf":
            wolf_seats = [
                number for number, role in self.game_state.roles.items()
                if role == "werewolf"
            ]
            private_information[seat_id].append(
                "Wolf team seats: "
                + ", ".join(str(number) for number in wolf_seats)
            )
        return InformationContext(
            public_information=public_information,
            private_information=private_information,
            visible_to=[seat_id],
        )

    def agent_input_for_seat(self, seat_id: str) -> WerewolfAgentInput:
        seat = self.get_seat_by_id(seat_id)
        visible_information = self.visible_information_for_seat(seat_id)
        private_information = visible_information.private_information.get(seat_id, [])
        public_history = [
            event.event_type
            for event in self.game_state.event_history
            if not event.event_type.lower().startswith("role")
        ]
        conversation_history = [
            f"{message.speaker}: {message.content}"
            for message in getattr(self, "conversation_messages", [])
        ]
        memory = self.memory_store.visible_for_seat(seat.seat_number)
        return WerewolfAgentInput(
            seat_id=seat_id,
            seat_number=seat.seat_number,
            role=seat.role,
            visible_information=visible_information,
            public_history=public_history,
            conversation_history=conversation_history,
            private_information=private_information,
            private_history=memory.private_history,
            memory=memory.model_dump(mode="json"),
            available_actions=self.phase_manager.available_actions(),
            current_phase=self.game_state.phase,
        )

    def get_seat_by_number(self, seat_number: int) -> SimulationSeat:
        for seat in self.seats:
            if seat.seat_number == seat_number:
                return seat
        raise ValueError(f"Seat number {seat_number} not found.")

    def get_seat_by_id(self, seat_id: str) -> SimulationSeat:
        for seat in self.seats:
            if seat.id == seat_id:
                return seat
        raise ValueError(f"Seat {seat_id} not found.")

    def record_event(
        self,
        event_type: str,
        payload: dict | None = None,
    ) -> SimulationEvent:
        event = self.game_state.add_event(event_type, payload or {})
        if hasattr(self, "memory_store"):
            self.memory_store.sync_public_events(self)
        return event

    def _set_phase(self, phase: str) -> None:
        self.state.current_phase = phase
        self.game_state.phase = phase

    def _mark_dead(self, seat_number: int, *, reason: str) -> SimulationSeat:
        seat = self.get_seat_by_number(seat_number)
        if not seat.alive:
            return seat
        seat.alive = False
        if seat_number in self.game_state.alive_players:
            self.game_state.alive_players.remove(seat_number)
        if seat_number not in self.game_state.dead_players:
            self.game_state.dead_players.append(seat_number)
        self.record_event("PLAYER_KILLED", {
            "seat_number": seat.seat_number,
            "seat_id": seat.id,
            "reason": reason,
        })
        self.game_state.death_order.append({
            "seat_number": seat.seat_number,
            "role": seat.role,
            "reason": reason,
            "round_number": self.game_state.day_number,
        })
        if seat.role == "hunter":
            self.game_state.hunter_pending_seat = seat.seat_number
            self.record_event("HUNTER_ACTION_AVAILABLE", {
                "seat_number": seat.seat_number,
            })
        if self.game_state.sheriff_seat == seat.seat_number:
            self.record_event("SHERIFF_BADGE_DECISION_REQUIRED", {
                "seat_number": seat.seat_number,
            })
        self.record_event("player_dead", {"seat": seat_number, "reason": reason})
        return seat

    def _execute(self, seat_number: int) -> SimulationSeat:
        seat = self._mark_dead(seat_number, reason="executed")
        if seat_number not in self.game_state.executed_players:
            self.game_state.executed_players.append(seat_number)
        self.record_event("PLAYER_EXECUTED", {
            "seat_number": seat.seat_number,
            "seat_id": seat.id,
        })
        return seat

    def _resolve_pending_night(self) -> list[int]:
        night_actions = [
            action
            for action in self.pending_actions
            if action.action_type in {"kill", "inspect", "save", "poison", "protect", "skip"}
        ]
        self.game_state.night_actions = []
        for action in night_actions:
            if action.action_type in {"skip", "shoot"}:
                continue
            self.game_state.night_actions.append(action)
            self.record_event(
                self._event_type_for_action(action),
                {"actor": action.actor_seat, "target": action.target_seat},
            )
        resolution = self.resolver.resolve_night(self.game_state.night_actions)
        self._record_inspection_results(self.game_state.night_actions)
        self.game_state.guard_protected_seat = resolution.protected_player
        if resolution.protected_player is not None:
            self.game_state.guard_last_protected_seat = resolution.protected_player
        self.game_state.last_night_deaths = list(resolution.killed_players)
        for seat_number in resolution.killed_players:
            self._mark_dead(seat_number, reason="night")
        self.record_event("NIGHT_RESOLVED", {
            "wolf_target": resolution.wolf_target,
            "saved_player": resolution.saved_player,
            "poisoned_player": resolution.poisoned_player,
            "protected_player": resolution.protected_player,
            "killed_players": resolution.killed_players,
        })
        self.pending_actions = [
            action
            for action in self.pending_actions
            if action.action_type not in {"kill", "inspect", "save", "poison", "protect", "skip"}
        ]
        self.check_win()
        return resolution.killed_players

    def _resolve_pending_votes(self) -> int | None:
        vote_actions = [
            action
            for action in self.pending_actions
            if action.action_type == "vote"
        ]
        self.game_state.votes = {}
        for action in vote_actions:
            if action.target_seat is None:
                continue
            self.game_state.votes[action.actor_seat] = action.target_seat
            self.record_event("vote", {
                "seat": action.actor_seat,
                "target": action.target_seat,
            })
        resolution = self._resolve_vote_actions(vote_actions)
        vote_record = {
            "round_number": self.game_state.day_number,
            "votes": dict(self.game_state.votes),
            "vote_counts": resolution.vote_counts,
            "tied_targets": resolution.tied_targets,
            "executed_player": resolution.executed_player,
        }
        self.game_state.vote_history.append(vote_record)
        self.record_event("VOTE_RESOLVED", {
            "vote_counts": resolution.vote_counts,
            "tied_targets": resolution.tied_targets,
            "executed_player": resolution.executed_player,
        })
        if resolution.executed_player is not None:
            self._execute(resolution.executed_player)
        else:
            self.record_event("NO_PLAYER_EXECUTED")
        self.pending_actions = [
            action
            for action in self.pending_actions
            if action.action_type != "vote"
        ]
        self.check_win()
        return resolution.executed_player

    def _record_inspection_results(self, actions: list[WerewolfAction]) -> None:
        for action in actions:
            if action.action_type != "inspect" or action.target_seat is None:
                continue
            target_role = self.game_state.roles.get(action.target_seat)
            result = "wolf" if target_role == "werewolf" else "not_wolf"
            message = f"Seat {action.target_seat} is {result}."
            seat_id = f"seat-{action.actor_seat}"
            self.state.information.private_information.setdefault(seat_id, []).append(message)
            self.memory_store.get_or_create(action.actor_seat).remember_private(message)
            self.record_event("SEER_RESULT_DELIVERED", {
                "seat_number": action.actor_seat,
                "target": action.target_seat,
                "result": result,
            })

    def _resolve_vote_actions(self, vote_actions: list[WerewolfAction]):
        if (
            self.game_state.sheriff_seat is None
            or self.game_state.badge_destroyed
        ):
            return self.resolver.resolve_votes(vote_actions)

        weighted_actions: list[WerewolfAction] = []
        sheriff = SheriffController(self)
        for action in vote_actions:
            if action.action_type != "vote" or action.target_seat is None:
                continue
            for _ in range(sheriff.vote_weight_for(action.actor_seat)):
                weighted_actions.append(action)
        return self.resolver.resolve_votes(weighted_actions)

    @staticmethod
    def _coerce_action(action: WerewolfAction | dict) -> WerewolfAction:
        if isinstance(action, WerewolfAction):
            return action
        return WerewolfAction.model_validate(action)

    @staticmethod
    def _event_type_for_action(action: WerewolfAction) -> str:
        event_map = {
            "kill": "wolf_kill",
            "inspect": "seer_inspect",
            "save": "witch_save",
            "poison": "witch_poison",
            "protect": "guard_protect",
            "shoot": "hunter_shoot",
        }
        return event_map.get(action.action_type, action.action_type)

    @staticmethod
    def _role_acts_at_night(role: str | None) -> bool:
        return role in {"werewolf", "seer", "witch", "guard"}

    def _has_guard(self) -> bool:
        return self.config.roles.get("guard", 0) > 0
