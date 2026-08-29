import asyncio
import re
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.simulation.games.werewolf.actions import WerewolfAction
from app.simulation.games.werewolf.agent import WerewolfAgentInput
from app.simulation.games.werewolf.channel_membership import (
    channel_id_for_private_chat,
    ensure_channel_membership,
    members_for_channel,
)
from app.simulation.games.werewolf.conversation import (
    WerewolfConversationService,
)
from app.simulation.games.werewolf.conversation_first import ConversationFirstWerewolfController
from app.simulation.games.werewolf.context_visibility import (
    build_channel_context,
    build_god_context_inspector,
    build_visible_context,
)
from app.simulation.games.werewolf.output_sanitizer import (
    extract_final_text,
    strip_internal_reasoning_blocks,
)
from app.simulation.games.werewolf.private_chat import (
    WerewolfPrivateChat,
    WerewolfPrivateChatMessage,
    WerewolfPrivateChatService,
)
from app.simulation.games.werewolf.runner import HeuristicWerewolfAgent
from app.simulation.games.werewolf.scheduling import (
    build_speaking_order,
    can_seat_act,
    ensure_scheduling_state,
    finish_generation_turn,
    get_active_vote_session,
    start_generation_turn,
    start_vote_session,
)


SoftPhase = Literal[
    "night",
    "wolf_discussion",
    "seer",
    "witch",
    "guard",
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
    "guard": "Guard private chat / 守卫私聊",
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
    "guard": "Ask the Guard who they want to protect. They cannot protect the same player on consecutive nights.",
    "hunter": "Ask the Hunter whether to shoot. Record only after God confirms.",
    "day": "God can publicly announce what players should know.",
    "discussion": "Mention a seat or start a temporary speaking queue.",
    "voting": "Collect votes and show vote count. God decides whether to mark anyone dead.",
    "last_word": "Mention the eliminated seat for a final statement.",
    "custom": "God can continue hosting freely. Tools only record what has happened.",
}

WEREWOLF_GENERATION_TIMEOUT_SECONDS = 75


def _generation_error_type(error: BaseException) -> str:
    if isinstance(error, asyncio.TimeoutError):
        return "GENERATION_TIMEOUT"
    message = str(error).lower()
    if "empty" in message and "response" in message:
        return "EMPTY_RESPONSE"
    return "PROVIDER_REQUEST_FAILED"


def _user_generation_message(error_type: str, seat_number: int) -> str:
    if error_type == "EMPTY_RESPONSE":
        return (
            f"Seat {seat_number} returned an empty response.\n"
            f"{seat_number}号返回了空回复。"
        )
    if error_type == "GENERATION_TIMEOUT":
        return (
            f"Seat {seat_number} generation timed out.\n"
            f"{seat_number}号发言超时。"
        )
    return (
        f"Seat {seat_number} failed to generate a response.\n"
        f"{seat_number}号发言失败。"
    )


class TemporarySpeakingQueue(BaseModel):
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    order: list[int] = Field(default_factory=list)
    current_index: int = 0
    active: bool = False
    direction: str = "clockwise"
    status: str = "idle"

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
    active_vote_session_id: str | None = None
    vote_voters: list[int] = Field(default_factory=list)
    vote_failures: list[dict] = Field(default_factory=list)
    detected_instruction: dict | None = None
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
        generation_timeout_seconds: float = WEREWOLF_GENERATION_TIMEOUT_SECONDS,
    ) -> None:
        self.engine = engine
        self.agent_factory = agent_factory or self._default_agent_factory
        self.generation_timeout_seconds = generation_timeout_seconds
        self.conversation = WerewolfConversationService(engine)
        self.private_chats = WerewolfPrivateChatService(engine)
        ensure_channel_membership(engine)
        if not hasattr(engine, "conversation_v5_state"):
            engine.conversation_v5_state = ConversationV5State()
        if not hasattr(engine, "player_types"):
            engine.player_types = {}
        if not hasattr(engine, "channel_generation_locks"):
            engine.channel_generation_locks = {}
        if not hasattr(engine, "public_speaking_lock"):
            engine.public_speaking_lock = asyncio.Lock()
        if not hasattr(engine, "vote_collection_lock"):
            engine.vote_collection_lock = asyncio.Lock()
        ensure_scheduling_state(engine)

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
            "active_vote_session_id": self.state.active_vote_session_id,
            "vote_voters": list(self.state.vote_voters),
            "vote_failures": list(self.state.vote_failures),
            "vote_counts": vote_counts,
            "detected_instruction": self.state.detected_instruction,
            "public_announced_deaths": list(self.state.public_announced_deaths),
            "possible_winner": self.state.possible_winner,
            "game_end_confirmed": self.state.game_end_confirmed,
            "channel_membership": getattr(self.engine, "channel_membership", {}),
            "turns": [
                turn.model_dump(mode="json")
                for turn in getattr(self.engine, "generation_turns", {}).values()
            ],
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
        instruction = self._parse_god_instruction(content)
        self.state.detected_instruction = instruction

        if instruction["type"] == "vote":
            self.start_vote_collection(voters=instruction.get("seats") or None)
            generated_vote = await self.collect_ai_votes(voters=instruction.get("seats") or None)
            generated.append({"vote_result": generated_vote})
        elif instruction["type"] in {"parallel_speech", "sequential_speech"}:
            seats = instruction.get("seats", [])
            for seat_number in seats:
                try:
                    result = await self.generate_public_speech(
                        seat_number,
                        allow_dead=instruction.get("allow_dead", False),
                        action_type="god_override" if instruction.get("allow_dead", False) else "normal_speech",
                    )
                except Exception as exc:
                    result = self._generation_failure(
                        seat_number=seat_number,
                        phase="public_speech",
                        error=exc,
                        channel_id="public",
                        request_id=str(uuid.uuid4()),
                    )
                generated.append(result)
        elif instruction["type"] == "queue":
            queue = TemporarySpeakingQueue(
                order=instruction["seats"],
                active=bool(instruction["seats"]),
                direction=instruction.get("direction", "clockwise"),
                status="pending" if instruction["seats"] else "idle",
            )
            self.state.temporary_queue = queue
            self.engine.record_event("TEMPORARY_SPEAKING_QUEUE_CREATED", {
                "order": queue.order,
                "direction": queue.direction,
            })

        return {
            "message": message.model_dump(mode="json"),
            "generated_messages": generated,
            "v5": self.snapshot(),
        }

    async def generate_public_speech(
        self,
        seat_number: int,
        *,
        allow_dead: bool = False,
        request_id: str | None = None,
        action_type: str | None = None,
    ) -> dict:
        seat = self.engine.get_seat_by_number(seat_number)
        action_type = action_type or ("last_words" if allow_dead else "normal_speech")
        allowed, reason = can_seat_act(
            self.engine,
            seat_number=seat_number,
            action_type=action_type,
            channel_id="public",
            god_override=allow_dead and action_type == "god_override",
        )
        request_id = request_id or str(uuid.uuid4())
        turn, should_execute = start_generation_turn(
            self.engine,
            seat=seat,
            channel_id="public",
            action_type=action_type,
            request_id=request_id,
        )
        if not should_execute:
            return turn.result or {
                "turn_id": turn.turn_id,
                "request_id": turn.request_id,
                "status": turn.status,
                "seat_number": seat_number,
            }
        if not allowed:
            result = {
                "skipped": True,
                "status": "SKIPPED",
                "reason": reason,
                "seat_number": seat_number,
                "turn_id": turn.turn_id,
                "request_id": turn.request_id,
                "channel_id": "public",
            }
            finish_generation_turn(self.engine, turn, status="SKIPPED", result=result)
            self.engine.record_event("AI_GENERATION_SKIPPED", {
                **result,
                "technical_only": True,
            })
            return result
        if self._is_human(seat_number):
            self.engine.record_event("HUMAN_TURN_WAITING", {
                "seat_number": seat_number,
                "channel_id": "public",
                "request_id": request_id,
                "turn_id": turn.turn_id,
                "soft_phase": self.state.soft_phase,
            })
            return {"waiting_for_human": True, "seat_number": seat_number}

        self._thinking(seat_number, "public_speech", channel_id="public", request_id=request_id, turn_id=turn.turn_id)
        try:
            content = await self._generate_natural_speech(
                seat,
                speech_type="public",
                current_phase=self.state.soft_phase,
            )
        except Exception as exc:
            failure = self._generation_failure(
                seat_number=seat_number,
                phase="public_speech",
                error=exc,
                channel_id="public",
                request_id=request_id,
                turn_id=turn.turn_id,
            )
            finish_generation_turn(
                self.engine,
                turn,
                status="TIMED_OUT" if failure.get("error_type") == "GENERATION_TIMEOUT" else "FAILED",
                result=failure,
            )
            return failure
        message = self.conversation.player_speech(
            seat_number=seat_number,
            content=content,
        )
        result = {
            **message.model_dump(mode="json"),
            "turn_id": turn.turn_id,
            "request_id": turn.request_id,
            "channel_id": "public",
        }
        finish_generation_turn(self.engine, turn, status="COMPLETED", result=result)
        self._generation_completed(
            seat_number,
            "public_speech",
            channel_id="public",
            request_id=request_id,
            turn_id=turn.turn_id,
        )
        return result

    async def queue_next_speaker(self) -> dict:
        async with self.engine.public_speaking_lock:
            queue = self.state.temporary_queue
            if not queue.active or queue.current is None:
                return {"message": None, "v5": self.snapshot()}
            queue.status = "running"
            failures = []
            skipped_dead = []
            while queue.active and queue.current is not None:
                seat_number = queue.current
                allowed, reason = can_seat_act(
                    self.engine,
                    seat_number=seat_number,
                    action_type="normal_speech",
                    channel_id="public",
                )
                if not allowed:
                    skipped_dead.append(seat_number)
                    seat = self.engine.get_seat_by_number(seat_number)
                    request_id = f"{queue.session_id}:seat:{seat_number}"
                    turn, _ = start_generation_turn(
                        self.engine,
                        seat=seat,
                        channel_id="public",
                        action_type="normal_speech",
                        request_id=request_id,
                    )
                    skipped = {
                        "skipped": True,
                        "status": "SKIPPED",
                        "reason": reason,
                        "seat_number": seat_number,
                        "turn_id": turn.turn_id,
                        "request_id": turn.request_id,
                        "channel_id": "public",
                    }
                    finish_generation_turn(self.engine, turn, status="SKIPPED", result=skipped)
                    self.engine.record_event("AI_GENERATION_SKIPPED", {
                        **skipped,
                        "technical_only": True,
                    })
                    queue.current_index += 1
                    continue

                message = await self.generate_public_speech(
                    seat_number,
                    allow_dead=False,
                    request_id=f"{queue.session_id}:seat:{seat_number}",
                    action_type="normal_speech",
                )
                queue.current_index += 1
                if message.get("failed") or message.get("skipped"):
                    failures.append(message)
                    continue

                if queue.current_index >= len(queue.order):
                    queue.active = False
                    queue.status = "completed"
                    self.engine.record_event("TEMPORARY_SPEAKING_QUEUE_COMPLETED", {
                        "order": queue.order,
                        "session_id": queue.session_id,
                    })
                return {
                    "message": message,
                    "failures": failures,
                    "skipped_dead": skipped_dead,
                    "v5": self.snapshot(),
                }

            queue.active = False
            queue.status = "completed"
            if failures:
                self.engine.record_event("TEMPORARY_SPEAKING_QUEUE_FAILED", {
                    "order": queue.order,
                    "session_id": queue.session_id,
                    "failures": [
                        {
                            "seat_number": item.get("seat_number"),
                            "error_type": item.get("error_type"),
                            "message": item.get("message"),
                        }
                        for item in failures
                    ],
                    "skipped_dead": skipped_dead,
                    "technical_only": True,
                })
            else:
                self.engine.record_event("TEMPORARY_SPEAKING_QUEUE_COMPLETED", {
                    "order": queue.order,
                    "session_id": queue.session_id,
                    "skipped_dead": skipped_dead,
                })
            return {
                "message": None,
                "failures": failures,
                "skipped_dead": skipped_dead,
                "all_failed": bool(failures),
                "v5": self.snapshot(),
            }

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
        session_id = self.state.temporary_queue.session_id
        self.state.temporary_queue = TemporarySpeakingQueue()
        self.engine.record_event("TEMPORARY_SPEAKING_QUEUE_STOPPED", {
            "order": order,
            "session_id": session_id,
        })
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
        seat = next(
            (
                item for item in self.engine.seats
                if self.engine.game_state.roles.get(item.seat_number, item.role) == role_id
            ),
            None,
        )
        if seat is None:
            raise ValueError(f"No {role_id} seat found.")
        return self.private_chats.create_chat(
            participants=[seat.seat_number],
            chat_type=role_id,
        )

    def god_private_message(
        self,
        *,
        chat_id: str,
        content: str,
        channel_id: str | None = None,
        request_id: str | None = None,
    ) -> WerewolfPrivateChatMessage:
        return self.private_chats.add_message(
            chat_id,
            speaker="God",
            content=content,
            god=True,
            source="human",
            channel_id=channel_id,
            request_id=request_id,
        )

    async def god_private_message_with_auto_response(
        self,
        *,
        chat_id: str,
        content: str,
    ) -> dict:
        chat = self.private_chats.get_chat(chat_id, god=True)
        channel_id = channel_id_for_private_chat(chat.chat_type, chat.id)
        request_id = str(uuid.uuid4())
        lock = self._channel_generation_lock(channel_id)
        async with lock:
            message = self.god_private_message(
                chat_id=chat_id,
                content=content,
                channel_id=channel_id,
                request_id=request_id,
            )
            generated_messages = await self._auto_respond_to_private_channel_unlocked(
                chat=chat,
                trigger_source=message.source,
                channel_id=channel_id,
                request_id=request_id,
                trigger_message_id=message.id,
            )
        return {
            "message": message.model_dump(mode="json"),
            "generated_messages": generated_messages,
            "channel": self._channel_summary(chat),
            "v5": self.snapshot(),
        }

    async def generate_private_reply(
        self,
        *,
        chat_id: str,
        seat_number: int | None = None,
        request_id: str | None = None,
        trigger_message_id: str | None = None,
    ) -> dict:
        chat = self.private_chats.get_chat(chat_id, god=True)
        channel_id = channel_id_for_private_chat(chat.chat_type, chat.id)
        candidates = [
            number for number in chat.participants
            if can_seat_act(
                self.engine,
                seat_number=number,
                action_type="private_reply" if chat.chat_type != "wolf" else "wolf_chat",
                channel_id=channel_id,
            )[0]
        ]
        if seat_number is None:
            seat_number = candidates[0] if candidates else None
        if seat_number is None or seat_number not in chat.participants:
            raise ValueError("No visible participant can reply in this channel.")
        seat = self.engine.get_seat_by_number(seat_number)
        allowed, reason = can_seat_act(
            self.engine,
            seat_number=seat_number,
            action_type="private_reply" if chat.chat_type != "wolf" else "wolf_chat",
            channel_id=channel_id,
        )
        request_id = request_id or str(uuid.uuid4())
        turn, should_execute = start_generation_turn(
            self.engine,
            seat=seat,
            channel_id=channel_id,
            action_type="private_reply" if chat.chat_type != "wolf" else "wolf_chat",
            request_id=request_id,
        )
        if not should_execute:
            return turn.result or {
                "turn_id": turn.turn_id,
                "request_id": turn.request_id,
                "channel_id": channel_id,
                "status": turn.status,
                "seat_number": seat_number,
            }
        if not allowed:
            result = {
                "skipped": True,
                "status": "SKIPPED",
                "reason": reason,
                "seat_number": seat_number,
                "turn_id": turn.turn_id,
                "request_id": turn.request_id,
                "channel_id": channel_id,
                "chat_id": chat.id,
            }
            finish_generation_turn(self.engine, turn, status="SKIPPED", result=result)
            self.engine.record_event("AI_GENERATION_SKIPPED", {
                **result,
                "technical_only": True,
            })
            return result
        if self._is_human(seat_number):
            self.engine.record_event("HUMAN_TURN_WAITING", {
                "seat_number": seat_number,
                "chat_id": chat_id,
                "channel_id": channel_id,
                "request_id": request_id,
                "turn_id": turn.turn_id,
                "soft_phase": self.state.soft_phase,
            })
            return {"waiting_for_human": True, "seat_number": seat_number}
        self._thinking(
            seat_number,
            chat.chat_type,
            channel_id=channel_id,
            request_id=request_id,
            turn_id=turn.turn_id,
            chat_id=chat.id,
        )
        speech_type = "wolf" if chat.chat_type == "wolf" else "private"
        try:
            content = await self._generate_natural_speech(
                seat,
                speech_type=speech_type,
                current_phase=self.state.soft_phase,
                private_chat=chat,
            )
        except Exception as exc:
            failure = self._generation_failure(
                seat_number=seat_number,
                phase=chat.chat_type,
                error=exc,
                chat_id=chat.id,
                channel_id=channel_id,
                request_id=request_id,
                turn_id=turn.turn_id,
            )
            finish_generation_turn(
                self.engine,
                turn,
                status="TIMED_OUT" if failure.get("error_type") == "GENERATION_TIMEOUT" else "FAILED",
                result=failure,
            )
            return failure
        message = self.private_chats.add_message(
            chat.id,
            speaker=f"Seat {seat_number}",
            speaker_seat=seat_number,
            content=content,
            source="ai",
            channel_id=channel_id,
            request_id=request_id,
            trigger_message_id=trigger_message_id,
        )
        result = {
            **message.model_dump(mode="json"),
            "turn_id": turn.turn_id,
            "request_id": turn.request_id,
            "channel_id": channel_id,
        }
        finish_generation_turn(self.engine, turn, status="COMPLETED", result=result)
        self._generation_completed(
            seat_number,
            chat.chat_type,
            channel_id=channel_id,
            request_id=request_id,
            turn_id=turn.turn_id,
            chat_id=chat.id,
        )
        return result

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

    async def _auto_respond_to_private_channel(
        self,
        *,
        chat: WerewolfPrivateChat,
        trigger_source: str,
    ) -> list[dict]:
        if trigger_source != "human":
            return []
        channel_id = channel_id_for_private_chat(chat.chat_type, chat.id)
        if channel_id == "public":
            return []
        lock = self._channel_generation_lock(channel_id)
        async with lock:
            return await self._auto_respond_to_private_channel_unlocked(
                chat=chat,
                trigger_source=trigger_source,
            )

    async def _auto_respond_to_private_channel_unlocked(
        self,
        *,
        chat: WerewolfPrivateChat,
        trigger_source: str,
        channel_id: str | None = None,
        request_id: str | None = None,
        trigger_message_id: str | None = None,
    ) -> list[dict]:
        if trigger_source != "human":
            return []
        channel_id = channel_id or channel_id_for_private_chat(chat.chat_type, chat.id)
        request_id = request_id or str(uuid.uuid4())
        generated: list[dict] = []
        for seat_number in self._eligible_auto_reply_seats(chat):
            try:
                result = await self.generate_private_reply(
                    chat_id=chat.id,
                    seat_number=seat_number,
                    request_id=f"{request_id}:seat:{seat_number}",
                    trigger_message_id=trigger_message_id,
                )
            except Exception as exc:
                result = self._generation_failure(
                    seat_number=seat_number,
                    phase=chat.chat_type,
                    error=exc,
                    chat_id=chat.id,
                    channel_id=channel_id,
                    request_id=f"{request_id}:seat:{seat_number}",
                )
            generated.append(result)
        return generated

    def _eligible_auto_reply_seats(self, chat: WerewolfPrivateChat) -> list[int]:
        channel_id = channel_id_for_private_chat(chat.chat_type, chat.id)
        if channel_id == "public":
            return []
        if chat.chat_type == "wolf":
            candidates = members_for_channel(self.engine, "wolves")
        elif chat.chat_type in {"seer", "witch", "guard"}:
            candidates = members_for_channel(self.engine, chat.chat_type)
        else:
            candidates = list(chat.participants)
        eligible: list[int] = []
        for seat_number in sorted(candidates):
            if seat_number not in chat.participants:
                continue
            seat = self.engine.get_seat_by_number(seat_number)
            if not seat.alive:
                continue
            if self._is_human(seat_number):
                self.engine.record_event("HUMAN_TURN_WAITING", {
                    "seat_number": seat_number,
                    "chat_id": chat.id,
                    "channel_id": channel_id,
                    "soft_phase": self.state.soft_phase,
                })
                continue
            eligible.append(seat_number)
        return eligible

    def _channel_generation_lock(self, channel_id: str) -> asyncio.Lock:
        locks = self.engine.channel_generation_locks
        if channel_id not in locks:
            locks[channel_id] = asyncio.Lock()
        return locks[channel_id]

    @staticmethod
    def _channel_summary(chat: WerewolfPrivateChat) -> dict:
        return {
            "id": chat.id,
            "chat_type": chat.chat_type,
            "channel_id": channel_id_for_private_chat(chat.chat_type, chat.id),
            "participants": list(chat.participants),
        }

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

    def record_guard_protect(
        self,
        *,
        actor_seat: int | None,
        target: int,
    ) -> dict:
        seat = self._role_actor("guard", actor_seat)
        if seat.seat_number not in self.engine.game_state.alive_players:
            raise ValueError("Guard actor must be alive.")
        if target not in self.engine.game_state.alive_players:
            raise ValueError("Guard can only protect alive players.")
        if target == self.engine.game_state.guard_last_protected_seat:
            raise ValueError("Cannot protect the same player on consecutive nights.")
        action = WerewolfAction(
            actor_seat=seat.seat_number,
            action_type="protect",
            target_seat=target,
        )
        self.engine.game_state.guard_protected_seat = target
        self.engine.submit_action(action)
        self.engine.record_event("GUARD_PROTECT_RECORDED", {
            "actor": seat.seat_number,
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

    def grant_sheriff_badge(self, *, seat_number: int) -> dict:
        self.engine.get_seat_by_number(seat_number)
        if seat_number not in self.engine.game_state.alive_players:
            raise ValueError("Sheriff badge can only be given to an alive player.")
        previous = self.engine.game_state.sheriff_seat
        self.engine.config.sheriff_enabled = True
        self.engine.game_state.sheriff_seat = seat_number
        self.engine.game_state.badge_destroyed = False
        if previous and previous != seat_number:
            event_type = "SHERIFF_BADGE_TRANSFERRED"
            payload = {"from": previous, "to": seat_number, "conversation_first": True}
            content = f"God transfers the sheriff badge from Seat {previous} to Seat {seat_number}."
        else:
            event_type = "SHERIFF_BADGE_GRANTED"
            payload = {"seat_number": seat_number, "conversation_first": True}
            content = f"God gives the sheriff badge to Seat {seat_number}."
        self.conversation.announcement(content)
        self.engine.record_event(event_type, payload)
        return {
            "sheriff": {
                "sheriff_seat": self.engine.game_state.sheriff_seat,
                "badge_destroyed": self.engine.game_state.badge_destroyed,
            },
            "v5": self.snapshot(),
        }

    def destroy_sheriff_badge(self) -> dict:
        previous = self.engine.game_state.sheriff_seat
        self.engine.config.sheriff_enabled = True
        self.engine.game_state.sheriff_seat = None
        self.engine.game_state.badge_destroyed = True
        self.conversation.announcement("God destroys the sheriff badge.")
        self.engine.record_event("SHERIFF_BADGE_DESTROYED", {
            "seat_number": previous,
            "conversation_first": True,
        })
        return {
            "sheriff": {
                "sheriff_seat": self.engine.game_state.sheriff_seat,
                "badge_destroyed": self.engine.game_state.badge_destroyed,
            },
            "v5": self.snapshot(),
        }

    def start_vote_collection(self, *, voters: list[int] | None = None) -> dict:
        self.state.vote_collection_active = True
        self.state.vote_voters = self._normalize_vote_voters(voters)
        self.state.vote_failures = []
        session = start_vote_session(self.engine, voters=self.state.vote_voters)
        self.state.active_vote_session_id = session.vote_session_id
        self.set_soft_phase("voting")
        self.engine.record_event("VOTE_COLLECTION_STARTED", {
            "round_number": self.engine.game_state.day_number,
            "vote_session_id": session.vote_session_id,
            "voters": self.state.vote_voters,
            "conversation_first": True,
        })
        return self.snapshot()

    async def collect_ai_votes(self, *, voters: list[int] | None = None) -> dict:
        async with self.engine.vote_collection_lock:
            self.state.vote_collection_active = True
            self.set_soft_phase("voting")
            selected_voters = self._normalize_vote_voters(voters or self.state.vote_voters or None)
            self.state.vote_voters = selected_voters
            session = get_active_vote_session(self.engine)
            if session is None:
                session = start_vote_session(self.engine, voters=selected_voters)
                self.state.active_vote_session_id = session.vote_session_id
            else:
                session.voters = selected_voters
            tasks = [
                self._collect_vote_for_seat(
                    self.engine.get_seat_by_number(seat_number),
                    vote_session_id=session.vote_session_id,
                )
                for seat_number in selected_voters
            ]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            votes = []
            failures = []
            for seat_number, result in zip(selected_voters, results):
                if isinstance(result, Exception):
                    failure = self._generation_failure(
                        seat_number=seat_number,
                        phase="voting",
                        error=result,
                        channel_id="public",
                        request_id=f"vote:{session.vote_session_id}:seat:{seat_number}",
                    )
                    failures.append(failure)
                    session.record_vote(seat_number, None)
                elif result.get("failed"):
                    failures.append(result)
                    session.record_vote(seat_number, None)
                elif result.get("vote"):
                    votes.append(result["vote"])
            session.failures = failures
            self.state.vote_failures = failures
            weighted_counts = self.vote_count()
            self.engine.record_event("VOTE_COUNT_UPDATED", {
                "vote_session_id": session.vote_session_id,
                "vote_counts": weighted_counts,
            })
            return {
                "vote_session_id": session.vote_session_id,
                "votes": votes,
                "failures": failures,
                "vote_counts": weighted_counts,
                "v5": self.snapshot(),
            }

    def vote_count(self) -> dict[int, float]:
        session = get_active_vote_session(self.engine)
        if session is None:
            return {}
        counts: dict[int, float] = {}
        alive = set(self.engine.game_state.alive_players)
        for voter, target in session.votes.items():
            if target is None or voter not in alive:
                continue
            counts[target] = counts.get(target, 0.0) + self._vote_weight(voter)
        return {
            target: int(count) if float(count).is_integer() else count
            for target, count in counts.items()
        }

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

    def context_inspector(self, seat_number: int, *, include_messages: bool = False) -> dict:
        return build_god_context_inspector(
            self.engine,
            viewer_seat=seat_number,
            current_phase=self._soft_phase_label(),
            conversation=self.conversation,
            private_chats=self.private_chats,
            include_messages=include_messages,
        )

    def ensure_seat_private_chat(self, seat_number: int) -> WerewolfPrivateChat:
        self.engine.get_seat_by_number(seat_number)
        chat_type = f"private:seat{seat_number}"
        for chat in self.private_chats.list_visible_chats(god=True):
            if chat.chat_type == chat_type:
                return chat
            if (
                chat.chat_type == "god_seat"
                and chat.participants == [seat_number]
            ):
                return chat
        return self.private_chats.create_chat(
            participants=[seat_number],
            chat_type=chat_type,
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
            content = await asyncio.wait_for(
                agent.speak(agent_input, speech_type=speech_type),
                timeout=self.generation_timeout_seconds,
            )
            content = strip_internal_reasoning_blocks(content)
            if not content:
                raise ValueError("Werewolf agent returned empty speech.")
            return content
        action = await asyncio.wait_for(
            agent.decide(agent_input),
            timeout=self.generation_timeout_seconds,
        )
        content = extract_final_text(action.metadata)
        if not content:
            raise ValueError("Agent did not provide speech content.")
        return content

    async def _collect_vote_for_seat(self, seat, *, vote_session_id: str) -> dict:
        allowed, reason = can_seat_act(
            self.engine,
            seat_number=seat.seat_number,
            action_type="vote",
            channel_id="public",
        )
        session = get_active_vote_session(self.engine)
        request_id = f"vote:{vote_session_id}:seat:{seat.seat_number}"
        turn, should_execute = start_generation_turn(
            self.engine,
            seat=seat,
            channel_id="public",
            action_type="vote",
            request_id=request_id,
        )
        if not should_execute:
            return turn.result or {
                "turn_id": turn.turn_id,
                "request_id": turn.request_id,
                "status": turn.status,
                "seat_number": seat.seat_number,
            }
        if not allowed:
            if session is not None:
                session.record_vote(seat.seat_number, None)
            result = {
                "skipped": True,
                "status": "SKIPPED",
                "reason": reason,
                "seat_number": seat.seat_number,
                "vote_session_id": vote_session_id,
                "turn_id": turn.turn_id,
                "request_id": turn.request_id,
                "channel_id": "public",
            }
            finish_generation_turn(self.engine, turn, status="SKIPPED", result=result)
            self.engine.record_event("VOTE_SKIPPED", {
                **result,
                "technical_only": True,
            })
            return result
        if self._is_human(seat.seat_number):
            self.engine.record_event("HUMAN_TURN_WAITING", {
                "seat_number": seat.seat_number,
                "soft_phase": "voting",
                "vote_session_id": vote_session_id,
                "channel_id": "public",
                "request_id": request_id,
                "turn_id": turn.turn_id,
            })
            return {"waiting_for_human": True, "seat_number": seat.seat_number}
        self._thinking(
            seat.seat_number,
            "voting",
            channel_id="public",
            request_id=request_id,
            turn_id=turn.turn_id,
        )
        agent_input = self._agent_input(
            seat,
            current_phase="voting",
            available_actions=["vote"],
        )
        try:
            action = await asyncio.wait_for(
                self.agent_factory(seat).decide(agent_input),
                timeout=self.generation_timeout_seconds,
            )
        except Exception as exc:
            failure = self._generation_failure(
                seat_number=seat.seat_number,
                phase="voting",
                error=exc,
                channel_id="public",
                request_id=request_id,
                turn_id=turn.turn_id,
            )
            if session is not None:
                session.record_vote(seat.seat_number, None)
            finish_generation_turn(
                self.engine,
                turn,
                status="TIMED_OUT" if failure.get("error_type") == "GENERATION_TIMEOUT" else "FAILED",
                result=failure,
            )
            return failure
        vote = action.to_werewolf_action(seat.seat_number)
        if vote.action_type == "vote" and vote.target_seat in self.engine.game_state.alive_players:
            if session is not None:
                session.record_vote(seat.seat_number, vote.target_seat)
            self.engine.record_event("VOTE_CAST", {
                "seat_number": seat.seat_number,
                "target": vote.target_seat,
                "vote_session_id": vote_session_id,
                "channel_id": "public",
                "request_id": request_id,
                "turn_id": turn.turn_id,
                "conversation_first": True,
            })
            result = {
                "vote_session_id": vote_session_id,
                "vote": vote.model_dump(mode="json"),
                "display": f"{seat.seat_number}号投{vote.target_seat}号",
                "turn_id": turn.turn_id,
                "request_id": turn.request_id,
                "channel_id": "public",
            }
            finish_generation_turn(self.engine, turn, status="COMPLETED", result=result)
            self._generation_completed(
                seat.seat_number,
                "voting",
                channel_id="public",
                request_id=request_id,
                turn_id=turn.turn_id,
            )
            return result
        if session is not None:
            session.record_vote(seat.seat_number, None)
        result = {
            "abstained": True,
            "seat_number": seat.seat_number,
            "vote_session_id": vote_session_id,
            "display": f"{seat.seat_number}号弃票",
            "turn_id": turn.turn_id,
            "request_id": turn.request_id,
            "channel_id": "public",
        }
        finish_generation_turn(self.engine, turn, status="COMPLETED", result=result)
        self._generation_completed(
            seat.seat_number,
            "voting",
            channel_id="public",
            request_id=request_id,
            turn_id=turn.turn_id,
        )
        return result

    def _generation_failure(
        self,
        *,
        seat_number: int,
        phase: str,
        error: BaseException,
        chat_id: str | None = None,
        channel_id: str = "public",
        request_id: str | None = None,
        turn_id: str | None = None,
    ) -> dict:
        error_type = _generation_error_type(error)
        payload = {
            "seat_number": seat_number,
            "phase": phase,
            "soft_phase": self.state.soft_phase,
            "channel_id": channel_id,
            "request_id": request_id,
            "turn_id": turn_id,
            "error_type": error_type,
            "message": _user_generation_message(error_type, seat_number),
            "technical_detail": getattr(error, "detail", str(error)),
            "technical_only": True,
        }
        provider_name = getattr(error, "provider_name", None)
        model = getattr(error, "model", None)
        if provider_name:
            payload["provider"] = provider_name
        if model:
            payload["model"] = model
        if chat_id is not None:
            payload["chat_id"] = chat_id
        self.engine.record_event("AI_GENERATION_FAILED", payload)
        self.engine.current_actor = None
        return {
            "failed": True,
            **payload,
        }

    def _generation_completed(
        self,
        seat_number: int,
        phase: str,
        *,
        channel_id: str = "public",
        request_id: str | None = None,
        turn_id: str | None = None,
        chat_id: str | None = None,
    ) -> None:
        self.engine.current_actor = None
        payload = {
            "seat_number": seat_number,
            "phase": phase,
            "soft_phase": self.state.soft_phase,
            "channel_id": channel_id,
            "request_id": request_id,
            "turn_id": turn_id,
        }
        if chat_id is not None:
            payload["chat_id"] = chat_id
        self.engine.record_event("AI_GENERATION_COMPLETED", payload)

    def _agent_input(
        self,
        seat,
        *,
        current_phase: str,
        available_actions: list[str],
        private_chat: WerewolfPrivateChat | None = None,
    ) -> WerewolfAgentInput:
        seat_id = seat.id
        if private_chat is not None:
            context = build_channel_context(
                self.engine,
                viewer_seat=seat.seat_number,
                current_phase=current_phase,
                conversation=self.conversation,
                channel_id=channel_id_for_private_chat(private_chat.chat_type, private_chat.id),
                private_chats=self.private_chats,
            )
        else:
            context = build_visible_context(
                self.engine,
                viewer_seat=seat.seat_number,
                current_phase=current_phase,
                conversation=self.conversation,
                private_chats=self.private_chats,
            )
        return WerewolfAgentInput(
            seat_id=seat_id,
            seat_number=seat.seat_number,
            role=seat.role,
            visible_information=context.visible_information,
            public_history=context.public_history,
            conversation_history=context.public_history,
            private_information=context.private_information,
            private_history=context.private_history,
            memory=context.memory,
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
        elif "守卫" in content or "guard" in normalized:
            self.state.soft_phase = "guard"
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
        normalized_direction = "counter_clockwise" if direction == "counter_clockwise" else "clockwise"
        order = build_speaking_order(
            self.engine.game_state.alive_players,
            start_seat=start_seat,
            direction=normalized_direction,
        )
        return TemporarySpeakingQueue(
            order=order,
            active=bool(order),
            direction=normalized_direction,
            status="pending" if order else "idle",
        )

    def _parse_god_instruction(self, content: str) -> dict:
        mentioned = self._mentioned_seats(content)
        if self._mentions_all(content):
            mentioned = list(self.engine.game_state.alive_players)

        if self._looks_like_vote_start(content):
            return {
                "type": "vote",
                "seats": self._normalize_vote_voters(mentioned or None),
                "description": "Vote collection / 投票收集",
            }

        explicit_speech = self._looks_like_speech_request(content)
        if mentioned and explicit_speech:
            return {
                "type": "parallel_speech" if self._looks_like_parallel_request(content) else "sequential_speech",
                "seats": mentioned,
                "allow_dead": True,
                "description": "Mentioned seat speech / 指定座位发言",
            }

        ranged = self._range_order_from_text(content)
        if ranged:
            return {
                "type": "sequential_speech",
                "seats": ranged,
                "allow_dead": False,
                "description": "Range speech order / 区间顺位发言",
            }

        listed = self._list_order_from_text(content)
        if listed:
            return {
                "type": "parallel_speech" if self._looks_like_parallel_request(content) else "sequential_speech",
                "seats": listed,
                "allow_dead": False,
                "description": "Listed speech order / 指定列表发言",
            }

        queue = self._queue_from_text(content)
        if queue:
            return {
                "type": "queue",
                "seats": queue.order,
                "direction": queue.direction,
                "description": "Temporary speaking queue / 临时发言队列",
            }

        return {"type": "none", "seats": [], "description": "No automated action / 无自动行动"}

    def _range_order_from_text(self, content: str) -> list[int]:
        if not self._looks_like_speech_request(content):
            return []
        match = re.search(r"(\d+)\s*(?:到|至|-)\s*(\d+)\s*号?.*?(?:依次|轮流|发言)", content)
        if not match:
            return []
        start = int(match.group(1))
        end = int(match.group(2))
        step = 1 if end >= start else -1
        seats = list(range(start, end + step, step))
        return [seat for seat in seats if seat in self.engine.game_state.alive_players]

    def _list_order_from_text(self, content: str) -> list[int]:
        if not self._looks_like_speech_request(content):
            return []
        if not re.search(r"(让|请|invite|ask)", content, re.I):
            return []
        found = []
        for match in re.finditer(r"(\d+)\s*号", content):
            seat = int(match.group(1))
            if seat not in found:
                found.append(seat)
        return found

    def _normalize_vote_voters(self, voters: list[int] | None = None) -> list[int]:
        alive = set(self.engine.game_state.alive_players)
        source = voters or list(self.engine.game_state.alive_players)
        normalized = []
        for seat in source:
            if seat in alive and seat not in normalized:
                normalized.append(seat)
        return normalized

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
    def _looks_like_speech_request(content: str) -> bool:
        lower = content.lower()
        return (
            any(keyword in content for keyword in ("发言", "说话", "回答", "回复", "接着说", "先说", "说"))
            or any(keyword in lower for keyword in ("speak", "reply", "answer", "respond"))
        )

    @staticmethod
    def _looks_like_parallel_request(content: str) -> bool:
        lower = content.lower()
        return (
            any(keyword in content for keyword in ("同时", "一起"))
            or "together" in lower
            or "parallel" in lower
        )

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

    def _thinking(
        self,
        seat_number: int,
        phase: str,
        *,
        channel_id: str = "public",
        request_id: str | None = None,
        turn_id: str | None = None,
        chat_id: str | None = None,
    ) -> None:
        self.engine.current_actor = seat_number
        payload = {
            "seat_number": seat_number,
            "phase": phase,
            "soft_phase": self.state.soft_phase,
            "channel_id": channel_id,
            "request_id": request_id,
            "turn_id": turn_id,
        }
        if chat_id is not None:
            payload["chat_id"] = chat_id
        self.engine.record_event("AI_THINKING", payload)

    def _vote_weight(self, voter: int) -> float:
        if (
            voter in self.engine.game_state.alive_players
            and self.engine.game_state.sheriff_seat == voter
            and not self.engine.game_state.badge_destroyed
        ):
            return 1.5
        return 1.0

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
        seat = self.engine.get_seat_by_number(seat_number)
        return (
            self.engine.player_types.get(seat_number, seat.player_type or "AI") == "HUMAN"
            or seat.player_type == "HUMAN"
        )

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
