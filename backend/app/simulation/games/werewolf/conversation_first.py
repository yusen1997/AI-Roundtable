import random
from collections import Counter
from typing import Any

from pydantic import BaseModel, Field

from app.simulation.games.werewolf.actions import WerewolfAction
from app.simulation.games.werewolf.agent import WerewolfAgentAction
from app.simulation.games.werewolf.conversation import WerewolfConversationService
from app.simulation.games.werewolf.private_chat import (
    WerewolfPrivateChat,
    WerewolfPrivateChatService,
)
from app.simulation.games.werewolf.runner import HeuristicWerewolfAgent


class WolfKillPreference(BaseModel):
    seat_number: int
    target: int | None = Field(default=None, ge=1)
    fallback_used: bool = False


class WolfKillDecision(BaseModel):
    preferences: list[WolfKillPreference] = Field(default_factory=list)
    target: int | None = Field(default=None, ge=1)
    tied_targets: list[int] = Field(default_factory=list)
    fallback_used: bool = False
    action: dict | None = None


class ConversationFirstWerewolfController:
    """Conversation-first layer on top of the existing Werewolf engine.

    It manages natural speech/chat and only submits structured actions after
    conversation has produced a decision. The resolver remains responsible for
    applying the rules.
    """

    def __init__(
        self,
        engine: Any,
        *,
        agent_factory=None,
    ) -> None:
        self.engine = engine
        self.agent_factory = agent_factory or self._default_agent_factory
        self.conversation = WerewolfConversationService(engine)
        self.private_chats = WerewolfPrivateChatService(engine)
        if not hasattr(engine, "player_types"):
            engine.player_types = {}

    async def run_wolf_discussion_rounds(
        self,
        *,
        rounds: int | None = None,
    ) -> list[dict]:
        rounds = rounds or getattr(self.engine.config, "wolf_discussion_rounds", 1)
        chat = self._get_or_create_wolf_chat()
        self._set_phase("wolf_discussion")
        self.engine.record_event("WOLF_DISCUSSION_STARTED", {
            "rounds": rounds,
            "wolves": chat.participants,
        })

        messages = []
        for round_index in range(1, rounds + 1):
            for seat in self._alive_wolves():
                if self._is_human(seat.seat_number):
                    self.engine.record_event("HUMAN_TURN_WAITING", {
                        "seat_number": seat.seat_number,
                        "phase": "wolf_discussion",
                    })
                    continue
                self._thinking(seat.seat_number, "wolf_discussion")
                try:
                    content = await self._generate_speech(
                        seat,
                        speech_type="wolf",
                        available_actions=["speak"],
                        phase="wolf_discussion",
                    )
                    message = self.private_chats.add_message(
                        chat.id,
                        speaker=f"Seat {seat.seat_number}",
                        speaker_seat=seat.seat_number,
                        content=content,
                    )
                except Exception as exc:
                    self.engine.record_event("AI_ERROR", {
                        "seat_number": seat.seat_number,
                        "phase": "wolf_discussion",
                        "error": str(exc),
                    })
                    message = self.private_chats.add_message(
                        chat.id,
                        speaker="System",
                        content=f"Seat {seat.seat_number} response failed.",
                        god=True,
                    )
                messages.append({
                    **message.model_dump(mode="json"),
                    "round_index": round_index,
                })
        self.engine.record_event("WOLF_DISCUSSION_COMPLETED", {
            "messages": len(messages),
        })
        return messages

    async def decide_wolf_kill(self) -> WolfKillDecision:
        self._set_phase("wolf_kill")
        self.engine.record_event("WOLF_KILL_DECISION_STARTED")
        valid_targets = self._valid_kill_targets()
        preferences: list[WolfKillPreference] = []

        for seat in self._alive_wolves():
            if self._is_human(seat.seat_number):
                self.engine.record_event("HUMAN_TURN_WAITING", {
                    "seat_number": seat.seat_number,
                    "phase": "wolf_kill",
                })
                continue
            self._thinking(seat.seat_number, "wolf_kill")
            target = None
            fallback_used = False
            try:
                agent_input = self._agent_input(
                    seat,
                    available_actions=["kill"],
                    phase="wolf_kill",
                )
                action = await self.agent_factory(seat).decide(agent_input)
                target = action.target
                if target not in valid_targets:
                    raise ValueError("Invalid wolf kill target.")
            except Exception as exc:
                fallback_used = True
                self.engine.record_event("AI_ERROR", {
                    "seat_number": seat.seat_number,
                    "phase": "wolf_kill",
                    "error": str(exc),
                    "fallback_used": True,
                })
                target = self._random_target(valid_targets)
            preferences.append(WolfKillPreference(
                seat_number=seat.seat_number,
                target=target,
                fallback_used=fallback_used,
            ))

        target, tied_targets = self._majority_target(
            [item.target for item in preferences if item.target is not None]
        )
        final_action = None
        if target is not None:
            actor = preferences[0].seat_number if preferences else self._alive_wolves()[0].seat_number
            action = WerewolfAction(
                actor_seat=actor,
                action_type="kill",
                target_seat=target,
                metadata={
                    "source": "wolf_team_decision",
                    "preferences": [item.model_dump(mode="json") for item in preferences],
                    "fallback_used": any(item.fallback_used for item in preferences),
                    "tied_targets": tied_targets,
                },
            )
            self.engine.submit_action(action)
            final_action = action.model_dump(mode="json")
        decision = WolfKillDecision(
            preferences=preferences,
            target=target,
            tied_targets=tied_targets,
            fallback_used=any(item.fallback_used for item in preferences),
            action=final_action,
        )
        self.engine.record_event("WOLF_KILL_DECIDED", decision.model_dump(mode="json"))
        return decision

    async def generate_public_speech(self, seat_number: int) -> dict:
        seat = self.engine.get_seat_by_number(seat_number)
        if not seat.alive:
            raise ValueError("Dead players cannot speak.")
        self._set_phase("discussion")
        if self._is_human(seat_number):
            self.engine.record_event("HUMAN_TURN_WAITING", {
                "seat_number": seat_number,
                "phase": "discussion",
            })
            return {"waiting_for_human": True, "seat_number": seat_number}
        self._thinking(seat_number, "discussion")
        content = await self._generate_speech(
            seat,
            speech_type="public",
            available_actions=["speak"],
            phase="discussion",
        )
        message = self.conversation.player_speech(
            seat_number=seat_number,
            content=content,
        )
        return message.model_dump(mode="json")

    async def generate_vote_actions(self) -> list[dict]:
        self._set_phase("voting")
        votes = []
        for seat in self._alive_seats():
            if self._is_human(seat.seat_number):
                self.engine.record_event("HUMAN_TURN_WAITING", {
                    "seat_number": seat.seat_number,
                    "phase": "voting",
                })
                continue
            self._thinking(seat.seat_number, "voting")
            action = await self._safe_action(
                seat,
                available_actions=["vote"],
                phase="voting",
                valid_targets=self._valid_vote_targets(seat.seat_number),
            )
            vote = action.to_werewolf_action(seat.seat_number)
            self.engine.submit_action(vote)
            self.engine.record_event("VOTE_CAST", {
                "seat_number": seat.seat_number,
                "target": vote.target_seat,
            })
            votes.append(vote.model_dump(mode="json"))
        return votes

    async def run_seer_private_interaction(
        self,
        *,
        seat_number: int | None = None,
    ) -> dict:
        seat = self._role_actor("seer", seat_number)
        chat = self._get_or_create_role_chat(seat.seat_number, "seer")
        self._set_phase("seer_action")
        self.private_chats.add_message(
            chat.id,
            speaker="God",
            content="Please choose your inspection target tonight.",
            god=True,
        )
        speech = await self._generate_speech(
            seat,
            speech_type="private",
            available_actions=["speak"],
            phase="seer_action",
        )
        self.private_chats.add_message(
            chat.id,
            speaker=f"Seat {seat.seat_number}",
            speaker_seat=seat.seat_number,
            content=speech,
        )
        action = await self._safe_action(
            seat,
            available_actions=["inspect"],
            phase="seer_action",
            valid_targets=self._valid_vote_targets(seat.seat_number),
        )
        werewolf_action = action.to_werewolf_action(seat.seat_number)
        self.engine.submit_action(werewolf_action)
        self.engine._record_inspection_results([werewolf_action])
        target_role = self.engine.game_state.roles.get(werewolf_action.target_seat)
        result = "wolf" if target_role == "werewolf" else "not wolf"
        system = self.private_chats.add_message(
            chat.id,
            speaker="System",
            content=f"Inspection result: Seat {werewolf_action.target_seat} is {result}.",
            god=True,
        )
        return {
            "speech": speech,
            "action": werewolf_action.model_dump(mode="json"),
            "result_message": system.model_dump(mode="json"),
        }

    async def run_witch_private_interaction(
        self,
        *,
        seat_number: int | None = None,
    ) -> dict:
        seat = self._role_actor("witch", seat_number)
        chat = self._get_or_create_role_chat(seat.seat_number, "witch")
        self._set_phase("witch_action")
        victim = self._latest_wolf_target()
        self.private_chats.add_message(
            chat.id,
            speaker="God",
            content=(
                f"Tonight's victim is Seat {victim}. Decide whether to save, poison, or pass."
                if victim else "No clear victim yet. Decide whether to save, poison, or pass."
            ),
            god=True,
        )
        speech = await self._generate_speech(
            seat,
            speech_type="private",
            available_actions=["speak"],
            phase="witch_action",
        )
        self.private_chats.add_message(
            chat.id,
            speaker=f"Seat {seat.seat_number}",
            speaker_seat=seat.seat_number,
            content=speech,
        )
        action = await self._safe_action(
            seat,
            available_actions=["save", "poison", "skip"],
            phase="witch_action",
            valid_targets=self._valid_vote_targets(seat.seat_number),
        )
        werewolf_action = action.to_werewolf_action(seat.seat_number)
        self.engine.submit_action(werewolf_action)
        system = self.private_chats.add_message(
            chat.id,
            speaker="System",
            content=f"Witch action recorded: {werewolf_action.action_type}.",
            god=True,
        )
        return {
            "speech": speech,
            "action": werewolf_action.model_dump(mode="json"),
            "result_message": system.model_dump(mode="json"),
        }

    async def generate_last_word(self, seat_number: int) -> dict:
        seat = self.engine.get_seat_by_number(seat_number)
        self._set_phase("last_word")
        self._thinking(seat_number, "last_word")
        content = await self._generate_speech(
            seat,
            speech_type="public",
            available_actions=["speak"],
            phase="last_word",
        )
        self.engine.game_state.last_words[seat_number] = content
        message = self.conversation.last_word(
            seat_number=seat_number,
            content=content,
        )
        return message.model_dump(mode="json")

    async def _generate_speech(
        self,
        seat,
        *,
        speech_type: str,
        available_actions: list[str],
        phase: str,
    ) -> str:
        agent = self.agent_factory(seat)
        agent_input = self._agent_input(
            seat,
            available_actions=available_actions,
            phase=phase,
        )
        if hasattr(agent, "speak"):
            return (await agent.speak(agent_input, speech_type=speech_type)).strip()
        action = await agent.decide(agent_input)
        content = (
            action.metadata.get("content")
            or action.metadata.get("reason")
            or ""
        ).strip()
        if not content:
            raise ValueError("Agent did not provide speech content.")
        return content

    async def _safe_action(
        self,
        seat,
        *,
        available_actions: list[str],
        phase: str,
        valid_targets: list[int],
    ) -> WerewolfAgentAction:
        agent_input = self._agent_input(
            seat,
            available_actions=available_actions,
            phase=phase,
        )
        try:
            action = await self.agent_factory(seat).decide(agent_input)
            if action.action in {"skip", "save"} and "skip" in available_actions:
                return action
            if action.action not in available_actions:
                raise ValueError("Unavailable action.")
            if action.action != "skip" and action.target not in valid_targets:
                raise ValueError("Invalid target.")
            return action
        except Exception as exc:
            self.engine.record_event("AI_ERROR", {
                "seat_number": seat.seat_number,
                "phase": phase,
                "error": str(exc),
                "fallback_used": True,
            })
            fallback_input = self._agent_input(
                seat,
                available_actions=available_actions,
                phase=phase,
            )
            return await HeuristicWerewolfAgent().decide(fallback_input)

    def _agent_input(
        self,
        seat,
        *,
        available_actions: list[str],
        phase: str,
    ):
        previous_phase = self.engine.game_state.phase
        self.engine.game_state.phase = phase
        try:
            agent_input = self.engine.agent_input_for_seat(seat.id)
        finally:
            self.engine.game_state.phase = previous_phase
        agent_input.current_phase = phase
        agent_input.available_actions = available_actions
        return agent_input

    def _set_phase(self, phase: str) -> None:
        try:
            self.engine.phase_manager.set_phase(phase)
        except ValueError:
            pass
        self.engine._set_phase(phase)

    def _thinking(self, seat_number: int, phase: str) -> None:
        self.engine.current_actor = seat_number
        self.engine.record_event("AI_THINKING", {
            "seat_number": seat_number,
            "phase": phase,
        })

    def _get_or_create_wolf_chat(self) -> WerewolfPrivateChat:
        wolf_chats = [
            chat for chat in self.private_chats.list_visible_chats(god=True)
            if chat.chat_type == "wolf"
        ]
        return wolf_chats[0] if wolf_chats else self.private_chats.create_wolf_chat()

    def _get_or_create_role_chat(
        self,
        seat_number: int,
        chat_type: str,
    ) -> WerewolfPrivateChat:
        chats = [
            chat for chat in self.private_chats.list_visible_chats(god=True)
            if chat.chat_type == chat_type and seat_number in chat.participants
        ]
        return chats[0] if chats else self.private_chats.create_chat(
            participants=[seat_number],
            chat_type=chat_type,
        )

    def _alive_wolves(self):
        return [
            seat for seat in self._alive_seats()
            if self.engine.game_state.roles.get(seat.seat_number) == "werewolf"
        ]

    def _alive_seats(self):
        return [seat for seat in self.engine.seats if seat.alive]

    def _role_actor(self, role_id: str, seat_number: int | None):
        if seat_number is not None:
            seat = self.engine.get_seat_by_number(seat_number)
            if self.engine.game_state.roles.get(seat.seat_number) != role_id:
                raise ValueError(f"Seat {seat_number} is not {role_id}.")
            return seat
        for seat in self._alive_seats():
            if self.engine.game_state.roles.get(seat.seat_number) == role_id:
                return seat
        raise ValueError(f"No alive {role_id} seat found.")

    def _valid_kill_targets(self) -> list[int]:
        wolf_numbers = {
            seat.seat_number for seat in self._alive_wolves()
        }
        return [
            seat.seat_number for seat in self._alive_seats()
            if seat.seat_number not in wolf_numbers
        ]

    def _valid_vote_targets(self, actor_seat: int) -> list[int]:
        return [
            seat.seat_number for seat in self._alive_seats()
            if seat.seat_number != actor_seat
        ]

    @staticmethod
    def _majority_target(targets: list[int]) -> tuple[int | None, list[int]]:
        if not targets:
            return None, []
        counts = Counter(targets)
        highest = max(counts.values())
        tied = [
            target for target, count in counts.items()
            if count == highest
        ]
        return random.choice(tied), tied

    @staticmethod
    def _random_target(valid_targets: list[int]) -> int | None:
        return random.choice(valid_targets) if valid_targets else None

    def _latest_wolf_target(self) -> int | None:
        for action in reversed(self.engine.pending_actions):
            if action.action_type == "kill":
                return action.target_seat
        return None

    def _is_human(self, seat_number: int) -> bool:
        return self.engine.player_types.get(seat_number, "AI") == "HUMAN"

    def _default_agent_factory(self, seat):
        from app.simulation.games.werewolf.llm_agent import LLMWerewolfAgent

        if seat.ai_model:
            return LLMWerewolfAgent(
                model_id=seat.ai_model,
                persona_type=seat.persona or "analyst",
                user_id=getattr(seat, "owner_user_id", None) or getattr(self.engine, "god_owner_user_id", None),
            )
        return HeuristicWerewolfAgent()
