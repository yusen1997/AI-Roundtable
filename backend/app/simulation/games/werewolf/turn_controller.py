from typing import Literal

from pydantic import BaseModel, Field

from app.simulation.games.werewolf.agent import WerewolfAgent
from app.simulation.games.werewolf.conversation import WerewolfConversationService
from app.simulation.games.werewolf.llm_agent import LLMWerewolfAgent
from app.simulation.games.werewolf.private_chat import WerewolfPrivateChatService
from app.simulation.games.werewolf.runner import HeuristicWerewolfAgent


TurnType = Literal["DISCUSSION", "VOTING", "NIGHT_ACTION"]
TurnStatus = Literal["WAITING", "THINKING", "GENERATING", "COMPLETED"]
PlayerType = Literal["AI", "HUMAN"]


class WerewolfTurnState(BaseModel):
    turn_type: TurnType = "DISCUSSION"
    status: TurnStatus = "WAITING"
    current_seat: int | None = Field(default=None, ge=1)
    order: list[int] = Field(default_factory=list)
    index: int = 0
    player_type: PlayerType = "AI"
    last_result: dict = Field(default_factory=dict)


class WerewolfTurnController:
    def __init__(
        self,
        engine,
        *,
        agent_factory=None,
    ) -> None:
        self.engine = engine
        self.agent_factory = agent_factory or self._default_agent_factory
        if not hasattr(engine, "turn_state"):
            engine.turn_state = WerewolfTurnState()
        if not hasattr(engine, "player_types"):
            engine.player_types = {}

    @property
    def state(self) -> WerewolfTurnState:
        return self.engine.turn_state

    def set_player_type(
        self,
        *,
        seat_number: int,
        player_type: PlayerType,
    ) -> WerewolfTurnState:
        self.engine.player_types[seat_number] = player_type
        self.state.player_type = player_type
        self.engine.record_event("PLAYER_TYPE_SET", {
            "seat_number": seat_number,
            "player_type": player_type,
        })
        return self.state

    def start_discussion(
        self,
        *,
        order: list[int] | None = None,
    ) -> WerewolfTurnState:
        self.state.turn_type = "DISCUSSION"
        self.state.order = order or list(self.engine.game_state.alive_players)
        self.state.index = 0
        self.state.current_seat = self.state.order[0] if self.state.order else None
        self.state.status = "WAITING"
        self.engine.phase_manager.set_phase("discussion")
        self.engine._set_phase("discussion")
        self.engine.record_event("TURN_DISCUSSION_STARTED", {
            "order": self.state.order,
        })
        return self.state

    async def generate_next_speech(self):
        if self.state.turn_type != "DISCUSSION" or not self.state.order:
            self.start_discussion()
        seat_number = self._current_or_next_seat()
        if seat_number is None:
            return self._complete_turn({"done": True})
        if self._is_human(seat_number):
            return self._wait_for_human(seat_number)

        seat = self.engine.get_seat_by_number(seat_number)
        self._thinking(seat_number, "discussion")
        action = await self._decide_for_seat(seat, ["speak"])
        self.state.status = "GENERATING"
        self.engine.record_event("AI_GENERATING", {
            "seat_number": seat_number,
            "phase": "discussion",
        })
        content = action.metadata.get("content") or action.metadata.get("reason") or (
            f"Seat {seat_number} is evaluating the discussion."
        )
        message = WerewolfConversationService(self.engine).player_speech(
            seat_number=seat_number,
            content=content,
        )
        self.engine.record_event("PLAYER_SPEECH", {
            "seat_number": seat_number,
            "content": content,
        })
        return self._advance_after_result({
            "seat_number": seat_number,
            "message": message.model_dump(mode="json"),
        })

    def start_voting(self) -> WerewolfTurnState:
        self.state.turn_type = "VOTING"
        self.state.order = list(self.engine.game_state.alive_players)
        self.state.index = 0
        self.state.current_seat = self.state.order[0] if self.state.order else None
        self.state.status = "WAITING"
        self.engine.phase_manager.set_phase("voting")
        self.engine._set_phase("voting")
        self.engine.record_event("TURN_VOTING_STARTED", {
            "order": self.state.order,
        })
        return self.state

    async def generate_votes(self):
        self.start_voting()
        votes = []
        for seat_number in list(self.state.order):
            if self._is_human(seat_number):
                self.engine.record_event("HUMAN_TURN_WAITING", {
                    "seat_number": seat_number,
                    "phase": "voting",
                })
                continue
            seat = self.engine.get_seat_by_number(seat_number)
            self._thinking(seat_number, "voting")
            action = await self._decide_for_seat(seat, ["vote"])
            vote = action.to_werewolf_action(seat_number)
            if vote.action_type != "vote" or vote.target_seat is None:
                action = await HeuristicWerewolfAgent().decide(
                    self.engine.agent_input_for_seat(seat.id)
                )
                vote = action.to_werewolf_action(seat_number)
            self.engine.submit_action(vote)
            self.engine.record_event("VOTE_CAST", {
                "seat_number": seat_number,
                "target": vote.target_seat,
            })
            votes.append(vote.model_dump(mode="json"))
        self.state.status = "COMPLETED"
        self.state.last_result = {"votes": votes}
        return self.state

    async def generate_night_actions(self):
        self.state.turn_type = "NIGHT_ACTION"
        self.state.status = "WAITING"
        actions = []
        for role_id, phase_id, available_actions in (
            ("werewolf", "wolf_action", ["kill"]),
            ("seer", "seer_action", ["inspect"]),
            ("witch", "witch_action", ["save", "poison", "skip"]),
            ("guard", "guard_action", ["protect", "skip"]),
        ):
            self.engine.phase_manager.set_phase(phase_id)
            self.engine._set_phase(phase_id)
            for seat in self._alive_seats_by_role(role_id):
                if self._is_human(seat.seat_number):
                    self.engine.record_event("HUMAN_TURN_WAITING", {
                        "seat_number": seat.seat_number,
                        "phase": phase_id,
                    })
                    continue
                self._thinking(seat.seat_number, phase_id)
                if role_id == "werewolf":
                    self._ensure_wolf_chat_message(seat.seat_number)
                action = await self._decide_for_seat(seat, available_actions)
                werewolf_action = action.to_werewolf_action(seat.seat_number)
                if werewolf_action.action_type not in available_actions:
                    fallback = await HeuristicWerewolfAgent().decide(
                        self.engine.agent_input_for_seat(seat.id)
                    )
                    werewolf_action = fallback.to_werewolf_action(seat.seat_number)
                self.engine.submit_action(werewolf_action)
                actions.append(werewolf_action.model_dump(mode="json"))
        killed = self.engine._resolve_pending_night()
        self.state.status = "COMPLETED"
        self.state.last_result = {"actions": actions, "killed_players": killed}
        return self.state

    def snapshot(self) -> dict:
        seat = None
        if self.state.current_seat is not None:
            try:
                seat = self.engine.get_seat_by_number(self.state.current_seat)
            except ValueError:
                seat = None
        return {
            **self.state.model_dump(mode="json"),
            "model": seat.ai_model if seat else None,
            "persona": seat.persona if seat else None,
            "role": seat.role if seat else None,
        }

    async def _decide_for_seat(self, seat, available_actions: list[str]):
        agent_input = self.engine.agent_input_for_seat(seat.id)
        agent_input.available_actions = available_actions
        try:
            return await self.agent_factory(seat).decide(agent_input)
        except Exception as exc:
            self.engine.record_event("AI_ERROR", {
                "seat_number": seat.seat_number,
                "phase": agent_input.current_phase,
                "error": str(exc),
            })
            return await HeuristicWerewolfAgent().decide(agent_input)

    def _thinking(self, seat_number: int, phase: str) -> None:
        self.state.current_seat = seat_number
        self.state.status = "THINKING"
        self.engine.record_event("AI_THINKING", {
            "seat_number": seat_number,
            "phase": phase,
        })

    def _current_or_next_seat(self) -> int | None:
        while self.state.index < len(self.state.order):
            seat_number = self.state.order[self.state.index]
            if seat_number in self.engine.game_state.alive_players:
                return seat_number
            self.state.index += 1
        return None

    def _advance_after_result(self, result: dict) -> WerewolfTurnState:
        self.state.last_result = result
        self.state.status = "COMPLETED"
        self.state.index += 1
        self.state.current_seat = (
            self.state.order[self.state.index]
            if self.state.index < len(self.state.order)
            else None
        )
        if self.state.current_seat is None:
            self.engine.record_event("TURN_DISCUSSION_COMPLETED")
        return self.state

    def _complete_turn(self, result: dict) -> WerewolfTurnState:
        self.state.status = "COMPLETED"
        self.state.last_result = result
        self.state.current_seat = None
        return self.state

    def _wait_for_human(self, seat_number: int) -> WerewolfTurnState:
        self.state.current_seat = seat_number
        self.state.status = "WAITING"
        self.engine.record_event("HUMAN_TURN_WAITING", {
            "seat_number": seat_number,
            "phase": self.state.turn_type.lower(),
        })
        return self.state

    def _ensure_wolf_chat_message(self, seat_number: int) -> None:
        service = WerewolfPrivateChatService(self.engine)
        wolf_chats = [
            chat for chat in service.list_visible_chats(god=True)
            if chat.chat_type == "wolf"
        ]
        chat = wolf_chats[0] if wolf_chats else service.create_wolf_chat()
        message = service.add_message(
            chat.id,
            speaker=f"Seat {seat_number}",
            speaker_seat=seat_number,
            content=(
                "I think we should compare who looked most dangerous in public "
                "before we lock the night target."
            ),
        )

    def _alive_seats_by_role(self, role_id: str):
        return [
            seat for seat in self.engine.seats
            if seat.alive and self.engine.game_state.roles.get(seat.seat_number) == role_id
        ]

    def _is_human(self, seat_number: int) -> bool:
        return self.engine.player_types.get(seat_number, "AI") == "HUMAN"

    def _default_agent_factory(self, seat) -> WerewolfAgent:
        if seat.ai_model:
            return LLMWerewolfAgent(
                model_id=seat.ai_model,
                persona_type=seat.persona or "analyst",
                user_id=getattr(seat, "owner_user_id", None) or getattr(self.engine, "god_owner_user_id", None),
            )
        return HeuristicWerewolfAgent()
