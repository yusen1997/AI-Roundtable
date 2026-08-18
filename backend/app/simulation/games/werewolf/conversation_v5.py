import re
from collections import Counter
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.simulation.games.werewolf.actions import WerewolfAction
from app.simulation.games.werewolf.agent import WerewolfAgentInput
from app.simulation.games.werewolf.conversation import (
    WerewolfConversationMessage,
    WerewolfConversationService,
)
from app.simulation.games.werewolf.conversation_first import ConversationFirstWerewolfController
from app.simulation.games.werewolf.private_chat import (
    WerewolfPrivateChat,
    WerewolfPrivateChatMessage,
    WerewolfPrivateChatService,
)
from app.simulation.games.werewolf.runner import HeuristicWerewolfAgent
from app.simulation.models import InformationContext


SoftPhase = Literal[
    "night",
    "wolf_discussion",
    "seer",
    "witch",
    "hunter",
    "day",
    "discussion",
    "voting",
    "last_word",
    "custom",
]


SOFT_PHASE_LABELS: dict[str, str] = {
    "night": "Night / 夜晚",
    "wolf_discussion": "Wolf discussion / 狼人讨论",
    "seer": "Seer private chat / 预言家私聊",
    "witch": "Witch private chat / 女巫私聊",
    "hunter": "Hunter skill / 猎人技能",
    "day": "Day / 白天",
    "discussion": "Discussion / 发言讨论",
    "voting": "Voting / 投票",
    "last_word": "Last word / 遗言",
    "custom": "Custom / 自定义",
}


SUGGESTIONS: dict[str, str] = {
    "night": "God can tell everyone to close their eyes, then open Wolf Chat.",
    "wolf_discussion": "Ask wolves to discuss targets. Record wolf kill only after God confirms.",
    "seer": "Ask the Seer who they want to inspect, then record the check.",
    "witch": "Tell the Witch the announced night victim privately, then record save/poison if needed.",
    "hunter": "Ask the Hunter whether to shoot. Record only after God confirms.",
    "day": "God can publicly announce what players should know.",
    "discussion": "Mention a seat or start a temporary speaking queue.",
    "voting": "Collect votes and show vote count. God decides whether to mark anyone dead.",
    "last_word": "Mention the eliminated seat for a final statement.",
    "custom": "God can continue hosting freely. Tools only record what has happened.",
}


class TemporarySpeakingQueue(BaseModel):
    order: list[int] = Field(default_factory=list)
    current_index: int = 0
    active: bool = False
    direction: str = "clockwise"

    @property
    def current(self) -> int | None:
        if not self.active or self.current_index >= len(self.order):
            return None
        return self.order[self.current_index]

    @property
    def next(self) -> int | None:
        next_index = self.current_index + 1
        if not self.active or next_index >= len(self.order):
            return None
        return self.order[next_index]


class ConversationV5State(BaseModel):
    soft_phase: SoftPhase = "night"
    custom_stage: str = ""
    public_announced_deaths: list[int] = Field(default_factory=list)
    temporary_queue: TemporarySpeakingQueue = Field(default_factory=TemporarySpeakingQueue)
    vote_collection_active: bool = False
    possible_winner: str | None = None
    game_end_confirmed: bool = False


class WerewolfConversationV5Controller:
    """Conversation-first God hosted layer.

    This layer intentionally treats existing workflow controllers as helpers.
    It stores conversation, soft guidance, public knowledge, and optional
    structured records without automatically advancing the full game flow.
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
        if not hasattr(engine, "conversation_v5_state"):
            engine.conversation_v5_state = ConversationV5State()
        if not hasattr(engine, "player_types"):
            engine.player_types = {}

    @property
    def state(self) -> ConversationV5State:
        return self.engine.conversation_v5_state

    def snapshot(self) -> dict:
        queue = self.state.temporary_queue
        vote_counts = self.vote_count()
        return {
            "mode": "conversation_hosted",
            "soft_phase": self.state.soft_phase,
            "soft_phase_label": self._soft_phase_label(),
            "custom_stage": self.state.custom_stage,
            "suggested_next_step": self.suggested_next_step(),
            "temporary_queue": {
                "active": queue.active,
                "order": queue.order,
                "current_index": queue.current_index,
                "current": queue.current,
                "next": queue.next,
                "direction": queue.direction,
            },
            "vote_collection_active": self.state.vote_collection_active,
            "vote_counts": vote_counts,
            "public_announced_deaths": list(self.state.public_announced_deaths),
            "possible_winner": self.state.possible_winner,
            "game_end_confirmed": self.state.game_end_confirmed,
        }

    def set_soft_phase(
        self,
        phase: SoftPhase,
        *,
        custom_stage: str = "",
    ) -> dict:
        self.state.soft_phase = phase
        self.state.custom_stage = custom_stage if phase == "custom" else ""
        self.engine.record_event("SOFT_PHASE_CHANGED", {
            "soft_phase": phase,
            "custom_stage": self.state.custom_stage,
        })
        return self.snapshot()

    async def god_public_message(self, content: str) -> dict:
        message = self.conversation.god_message(content)
        self._sync_public_knowledge_from_god_message(content)
        self._update_soft_phase_from_text(content)
        generated: list[dict] = []

        mentioned = self._mentioned_seats(content)
        if self._mentions_all(content):
            mentioned = list(self.engine.game_state.alive_players)
        for seat_number in mentioned:
            generated.append(await self.generate_public_speech(seat_number))

        queue = self._queue_from_text(content)
        if queue:
            self.state.temporary_queue = queue
            self.engine.record_event("TEMPORARY_SPEAKING_QUEUE_CREATED", {
                "order": queue.order,
                "direction": queue.direction,
            })

        if self._looks_like_vote_start(content):
            self.start_vote_collection()

        return {
            "message": message.model_dump(mode="json"),
            "generated_messages": generated,
            "v5": self.snapshot(),
        }

    async def generate_public_speech(
        self,
        seat_number: int,
        *,
        allow_dead: bool = True,
    ) -> dict:
        seat = self.engine.get_seat_by_number(seat_number)
        if not seat.alive and not allow_dead:
            raise ValueError("Dead players cannot speak unless God allows a last word.")
        if self._is_human(seat_number):
            self.engine.record_event("HUMAN_TURN_WAITING", {
                "seat_number": seat_number,
                "soft_phase": self.state.soft_phase,
            })
            return {"waiting_for_human": True, "seat_number": seat_number}

        self._thinking(seat_number, "public_speech")
        content = await self._generate_natural_speech(
            seat,
            speech_type="public",
            current_phase=self.state.soft_phase,
        )
        message = self.conversation.player_speech(
            seat_number=seat_number,
            content=content,
        )
        return message.model_dump(mode="json")

    async def queue_next_speaker(self) -> dict:
        queue = self.state.temporary_queue
        if not queue.active or queue.current is None:
            return {"message": None, "v5": self.snapshot()}
        seat_number = queue.current
        message = await self.generate_public_speech(seat_number)
        queue.current_index += 1
        if queue.current_index >= len(queue.order):
            queue.active = False
            self.engine.record_event("TEMPORARY_SPEAKING_QUEUE_COMPLETED", {
                "order": queue.order,
            })
        return {"message": message, "v5": self.snapshot()}

    def queue_skip(self) -> dict:
        queue = self.state.temporary_queue
        skipped = queue.current
        if queue.active:
            queue.current_index += 1
            if queue.current_index >= len(queue.order):
                queue.active = False
        self.engine.record_event("TEMPORARY_SPEAKING_QUEUE_SKIPPED", {
            "seat_number": skipped,
        })
        return self.snapshot()

    def queue_stop(self) -> dict:
        order = list(self.state.temporary_queue.order)
        self.state.temporary_queue = TemporarySpeakingQueue()
        self.engine.record_event("TEMPORARY_SPEAKING_QUEUE_STOPPED", {"order": order})
        return self.snapshot()

    def start_queue(self, *, start_seat: int, direction: str = "clockwise") -> dict:
        self.state.temporary_queue = self._build_queue(start_seat, direction)
        self.engine.record_event("TEMPORARY_SPEAKING_QUEUE_CREATED", {
            "order": self.state.temporary_queue.order,
            "direction": self.state.temporary_queue.direction,
        })
        return self.snapshot()

    def ensure_wolf_chat(self) -> WerewolfPrivateChat:
        for chat in self.private_chats.list_visible_chats(god=True):
            if chat.chat_type == "wolf":
                return chat
        return self.private_chats.create_wolf_chat()

    def ensure_role_chat(self, role_id: str) -> WerewolfPrivateChat:
        for chat in self.private_chats.list_visible_chats(god=True):
            if chat.chat_type == role_id:
                return chat
        seat = self._role_actor(role_id)
        return self.private_chats.create_chat(
            participants=[seat.seat_number],
            chat_type=role_id,
        )

    def god_private_message(
        self,
        *,
        chat_id: str,
        content: str,
    ) -> WerewolfPrivateChatMessage:
        return self.private_chats.add_message(
            chat_id,
            speaker="God",
            content=content,
            god=True,
        )

    async def generate_private_reply(
        self,
        *,
        chat_id: str,
        seat_number: int | None = None,
    ) -> dict:
        chat = self.private_chats.get_chat(chat_id, god=True)
        candidates = [
            number for number in chat.participants
            if self.engine.get_seat_by_number(number).alive
        ]
        if seat_number is None:
            seat_number = candidates[0] if candidates else None
        if seat_number is None or seat_number not in chat.participants:
            raise ValueError("No visible participant can reply in this channel.")
        seat = self.engine.get_seat_by_number(seat_number)
        if self._is_human(seat_number):
            self.engine.record_event("HUMAN_TURN_WAITING", {
                "seat_number": seat_number,
                "chat_id": chat_id,
                "soft_phase": self.state.soft_phase,
            })
            return {"waiting_for_human": True, "seat_number": seat_number}
        self._thinking(seat_number, chat.chat_type)
        speech_type = "wolf" if chat.chat_type == "wolf" else "private"
        content = await self._generate_natural_speech(
            seat,
            speech_type=speech_type,
            current_phase=self.state.soft_phase,
            private_chat=chat,
        )
        message = self.private_chats.add_message(
            chat.id,
            speaker=f"Seat {seat_number}",
            speaker_seat=seat_number,
            content=content,
        )
        return message.model_dump(mode="json")

    async def generate_wolf_chat_round(self) -> list[dict]:
        chat = self.ensure_wolf_chat()
        self.set_soft_phase("wolf_discussion")
        messages = []
        for seat_number in chat.participants:
            seat = self.engine.get_seat_by_number(seat_number)
            if seat.alive:
                messages.append(await self.generate_private_reply(
                    chat_id=chat.id,
                    seat_number=seat_number,
                ))
        return messages

    def record_wolf_kill(self, *, actor_seat: int | None, target: int) -> dict:
        actor = actor_seat or self._first_alive_wolf()
        action = WerewolfAction(actor_seat=actor, action_type="kill", target_seat=target)
        self.engine.submit_action(action)
        self.engine.record_event("WOLF_KILL_RECORDED", {
            "actor": actor,
            "target": target,
            "conversation_first": True,
        })
        self._suggest_win_without_ending()
        return {"action": action.model_dump(mode="json"), "v5": self.snapshot()}

    def record_seer_check(self, *, actor_seat: int | None, target: int) -> dict:
        seat = self._role_actor("seer", actor_seat)
        action = WerewolfAction(
            actor_seat=seat.seat_number,
            action_type="inspect",
            target_seat=target,
        )
        self.engine.submit_action(action)
        self.engine._record_inspection_results([action])
        self.engine.record_event("SEER_CHECK_RECORDED", {
            "actor": seat.seat_number,
            "target": target,
            "conversation_first": True,
        })
        return {"action": action.model_dump(mode="json"), "v5": self.snapshot()}

    def record_witch_action(
        self,
        *,
        actor_seat: int | None,
        action_type: str,
        target: int | None = None,
    ) -> dict:
        if action_type not in {"save", "poison", "skip"}:
            raise ValueError("Witch action must be save, poison, or skip.")
        seat = self._role_actor("witch", actor_seat)
        action = WerewolfAction(
            actor_seat=seat.seat_number,
            action_type=action_type,
            target_seat=target,
        )
        self.engine.submit_action(action)
        self.engine.record_event("WITCH_ACTION_RECORDED", {
            "actor": seat.seat_number,
            "action": action_type,
            "target": target,
            "conversation_first": True,
        })
        return {"action": action.model_dump(mode="json"), "v5": self.snapshot()}

    def record_hunter_shot(
        self,
        *,
        actor_seat: int,
        target: int | None,
    ) -> dict:
        action = WerewolfAction(
            actor_seat=actor_seat,
            action_type="shoot" if target else "skip",
            target_seat=target,
        )
        self.engine.submit_action(action)
        self.engine.record_event("HUNTER_SHOT_RECORDED", {
            "actor": actor_seat,
            "target": target,
            "conversation_first": True,
        })
        return {"action": action.model_dump(mode="json"), "v5": self.snapshot()}

    def start_vote_collection(self) -> dict:
        self.state.vote_collection_active = True
        self.set_soft_phase("voting")
        self.engine.record_event("VOTE_COLLECTION_STARTED", {
            "round_number": self.engine.game_state.day_number,
            "conversation_first": True,
        })
        return self.snapshot()

    async def collect_ai_votes(self) -> dict:
        self.state.vote_collection_active = True
        self.set_soft_phase("voting")
        votes = []
        for seat in self._alive_seats():
            if self._is_human(seat.seat_number):
                self.engine.record_event("HUMAN_TURN_WAITING", {
                    "seat_number": seat.seat_number,
                    "soft_phase": "voting",
                })
                continue
            self._thinking(seat.seat_number, "voting")
            agent_input = self._agent_input(
                seat,
                current_phase="voting",
                available_actions=["vote"],
            )
            try:
                action = await self.agent_factory(seat).decide(agent_input)
            except Exception:
                action = await HeuristicWerewolfAgent().decide(agent_input)
            vote = action.to_werewolf_action(seat.seat_number)
            if vote.action_type == "vote" and vote.target_seat is not None:
                self.engine.submit_action(vote)
                self.engine.record_event("VOTE_CAST", {
                    "seat_number": seat.seat_number,
                    "target": vote.target_seat,
                    "conversation_first": True,
                })
                votes.append(vote.model_dump(mode="json"))
        self.engine.record_event("VOTE_COUNT_UPDATED", {"vote_counts": self.vote_count()})
        return {"votes": votes, "vote_counts": self.vote_count(), "v5": self.snapshot()}

    def vote_count(self) -> dict[int, int]:
        targets = [
            action.target_seat for action in self.engine.pending_actions
            if action.action_type == "vote" and action.target_seat is not None
        ]
        return dict(Counter(targets))

    def mark_dead(
        self,
        *,
        seat_number: int,
        reason: str = "manual",
    ) -> dict:
        seat = self.engine.kill_player(seat_number)
        self.engine.record_event("GOD_MARKED_DEAD", {
            "seat_number": seat_number,
            "reason": reason,
            "conversation_first": True,
        })
        self._suggest_win_without_ending()
        return {"seat": seat.model_dump(mode="json"), "v5": self.snapshot()}

    def mark_alive(self, *, seat_number: int) -> dict:
        seat = self.engine.get_seat_by_number(seat_number)
        seat.alive = True
        if seat_number not in self.engine.game_state.alive_players:
            self.engine.game_state.alive_players.append(seat_number)
            self.engine.game_state.alive_players.sort()
        if seat_number in self.engine.game_state.dead_players:
            self.engine.game_state.dead_players.remove(seat_number)
        self.engine.record_event("GOD_MARKED_ALIVE", {
            "seat_number": seat_number,
            "conversation_first": True,
        })
        self.state.possible_winner = None
        return {"seat": seat.model_dump(mode="json"), "v5": self.snapshot()}

    def suggest_winner(self) -> dict:
        self._suggest_win_without_ending()
        return self.snapshot()

    def confirm_game_end(self, winning_team: str | None = None) -> dict:
        winner = winning_team or self.state.possible_winner
        if not winner:
            result = self.engine.resolver.check_win(self.engine.game_state)
            winner = result["winner"] if result else "unknown"
        self.engine.end_game(winner)
        self.state.game_end_confirmed = True
        self.conversation.add_message(
            message_type="GAME_RESULT",
            speaker="God",
            content=f"Game ended. Winner: {winner}.",
        )
        return self.snapshot()

    def public_agent_input_for_seat(self, seat_number: int) -> WerewolfAgentInput:
        seat = self.engine.get_seat_by_number(seat_number)
        return self._agent_input(
            seat,
            current_phase=self.state.soft_phase,
            available_actions=["speak"],
        )

    def suggested_next_step(self) -> str:
        queue = self.state.temporary_queue
        if queue.active:
            return (
                f"Current speaker: Seat {queue.current}. Next: Seat {queue.next}."
                if queue.current else "Speaking queue has finished."
            )
        if self.state.possible_winner:
            return f"System detects a possible {self.state.possible_winner} win. God may confirm game end."
        return SUGGESTIONS.get(self.state.soft_phase, SUGGESTIONS["custom"])

    async def _generate_natural_speech(
        self,
        seat,
        *,
        speech_type: str,
        current_phase: str,
        private_chat: WerewolfPrivateChat | None = None,
    ) -> str:
        agent = self.agent_factory(seat)
        agent_input = self._agent_input(
            seat,
            current_phase=current_phase,
            available_actions=["speak"],
            private_chat=private_chat,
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

    def _agent_input(
        self,
        seat,
        *,
        current_phase: str,
        available_actions: list[str],
        private_chat: WerewolfPrivateChat | None = None,
    ) -> WerewolfAgentInput:
        seat_id = seat.id
        public_messages = self.conversation.list_messages()
        public_history = [
            f"{message.speaker}: {message.content}"
            for message in public_messages
        ]
        private_history = list(self.engine.memory_store.visible_for_seat(seat.seat_number).private_history)
        private_information = list(self.engine.state.information.private_information.get(seat_id, []))
        if private_chat is not None:
            private_history.extend(
                f"{message.speaker}: {message.content}"
                for message in private_chat.messages
            )
        memory = self.engine.memory_store.visible_for_seat(seat.seat_number)
        memory_payload = memory.model_dump(mode="json")
        memory_payload["public_messages"] = public_history
        memory_payload["publicly_announced_deaths"] = list(self.state.public_announced_deaths)
        if private_chat and private_chat.chat_type == "wolf":
            memory_payload["wolf_messages"] = [
                f"{message.speaker}: {message.content}"
                for message in private_chat.messages
            ]
        visible = InformationContext(
            public_information=[
                f"Soft phase: {self._soft_phase_label()}",
                f"Alive players: {self.engine.game_state.alive_players}",
                f"Publicly announced deaths: {self.state.public_announced_deaths}",
                "Public knowledge comes only from Public Hall and God announcements.",
            ],
            private_information={seat_id: private_information},
            visible_to=[seat_id],
        )
        return WerewolfAgentInput(
            seat_id=seat_id,
            seat_number=seat.seat_number,
            role=seat.role,
            visible_information=visible,
            public_history=public_history,
            conversation_history=public_history,
            private_information=private_information,
            private_history=private_history,
            memory=memory_payload,
            available_actions=available_actions,
            current_phase=current_phase,
        )

    def _sync_public_knowledge_from_god_message(self, content: str) -> None:
        for match in re.finditer(r"(?:Seat\s*)?(\d+)\s*(?:号)?\s*(?:died|dead|死亡|出局|倒牌)", content, re.I):
            seat_number = int(match.group(1))
            if seat_number not in self.state.public_announced_deaths:
                self.state.public_announced_deaths.append(seat_number)
        self.engine.record_event("PUBLIC_KNOWLEDGE_UPDATED", {
            "public_announced_deaths": self.state.public_announced_deaths,
        })

    def _update_soft_phase_from_text(self, content: str) -> None:
        normalized = content.lower()
        if "狼人" in content and ("睁眼" in content or "商量" in content):
            self.state.soft_phase = "wolf_discussion"
        elif "预言家" in content or "seer" in normalized:
            self.state.soft_phase = "seer"
        elif "女巫" in content or "witch" in normalized:
            self.state.soft_phase = "witch"
        elif "天黑" in content or "night" in normalized:
            self.state.soft_phase = "night"
        elif "天亮" in content or "day" in normalized:
            self.state.soft_phase = "day"
        elif self._looks_like_vote_start(content):
            self.state.soft_phase = "voting"

    def _queue_from_text(self, content: str) -> TemporarySpeakingQueue | None:
        match = re.search(r"从\s*(\d+)\s*号?.*?(顺时针|逆时针)", content)
        if not match:
            match = re.search(r"from\s*(?:seat\s*)?(\d+).*?(clockwise|counter[-_\s]?clockwise)", content, re.I)
        if not match:
            return None
        start_seat = int(match.group(1))
        direction_text = match.group(2).lower()
        direction = "counter_clockwise" if "逆" in direction_text or "counter" in direction_text else "clockwise"
        return self._build_queue(start_seat, direction)

    def _build_queue(self, start_seat: int, direction: str) -> TemporarySpeakingQueue:
        from app.simulation.games.werewolf.voting import build_discussion_order

        order = build_discussion_order(
            self.engine.game_state.alive_players,
            start_seat=start_seat,
            direction="counter_clockwise" if direction == "counter_clockwise" else "clockwise",
        )
        return TemporarySpeakingQueue(
            order=order.order,
            active=bool(order.order),
            direction=order.direction,
        )

    @staticmethod
    def _mentioned_seats(content: str) -> list[int]:
        found = []
        for match in re.finditer(r"@(?:Seat)?\s*(\d+)|@?(\d+)\s*号", content, re.I):
            seat = int(match.group(1) or match.group(2))
            if seat not in found:
                found.append(seat)
        return found

    @staticmethod
    def _mentions_all(content: str) -> bool:
        return "@all" in content.lower() or "@所有人" in content

    @staticmethod
    def _looks_like_vote_start(content: str) -> bool:
        lower = content.lower()
        return "开始投票" in content or "start voting" in lower or "start vote" in lower

    def _soft_phase_label(self) -> str:
        if self.state.soft_phase == "custom" and self.state.custom_stage:
            return self.state.custom_stage
        return SOFT_PHASE_LABELS.get(self.state.soft_phase, SOFT_PHASE_LABELS["custom"])

    def _suggest_win_without_ending(self) -> None:
        result = self.engine.resolver.check_win(self.engine.game_state)
        self.state.possible_winner = result["winner"] if result else None
        if result:
            self.engine.record_event("WIN_CONDITION_SUGGESTED", {
                "winner": result["winner"],
                "conversation_first": True,
            })

    def _thinking(self, seat_number: int, phase: str) -> None:
        self.engine.current_actor = seat_number
        self.engine.record_event("AI_THINKING", {
            "seat_number": seat_number,
            "phase": phase,
            "soft_phase": self.state.soft_phase,
        })

    def _alive_seats(self):
        return [seat for seat in self.engine.seats if seat.alive]

    def _role_actor(self, role_id: str, seat_number: int | None = None):
        if seat_number is not None:
            seat = self.engine.get_seat_by_number(seat_number)
            if self.engine.game_state.roles.get(seat.seat_number) != role_id:
                raise ValueError(f"Seat {seat_number} is not {role_id}.")
            return seat
        for seat in self._alive_seats():
            if self.engine.game_state.roles.get(seat.seat_number) == role_id:
                return seat
        raise ValueError(f"No alive {role_id} seat found.")

    def _first_alive_wolf(self) -> int:
        return self._role_actor("werewolf").seat_number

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


def conversation_v5_snapshot(engine: Any) -> dict:
    return WerewolfConversationV5Controller(engine).snapshot()
