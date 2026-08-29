import asyncio
import random
from collections.abc import Callable
from typing import Awaitable

from app.simulation.games.werewolf.agent import (
    WerewolfAgent,
    WerewolfAgentAction,
    WerewolfAgentInput,
)
from app.simulation.games.werewolf.llm_agent import LLMWerewolfAgent
from app.simulation.games.werewolf.result import WerewolfResult, build_werewolf_result


AgentFactory = Callable[[object], WerewolfAgent]


class HeuristicWerewolfAgent(WerewolfAgent):
    """Safe fallback for empty seats and tests; not an AI provider."""

    async def decide(self, input: WerewolfAgentInput) -> WerewolfAgentAction:
        target = self._random_target(input)
        if "speak" in input.available_actions:
            return WerewolfAgentAction(
                action="speak",
                metadata={
                    "content": (
                        f"Seat {input.seat_number}: I am evaluating public events "
                        "and looking for contradictions."
                    )
                },
            )
        if "vote" in input.available_actions:
            return WerewolfAgentAction(
                action="vote",
                target=target,
                metadata={"fallback_used": True},
            )
        if "kill" in input.available_actions:
            return WerewolfAgentAction(
                action="kill",
                target=target,
                metadata={"fallback_used": True},
            )
        if "inspect" in input.available_actions:
            return WerewolfAgentAction(
                action="inspect",
                target=target,
                metadata={"fallback_used": True},
            )
        if "protect" in input.available_actions:
            return WerewolfAgentAction(
                action="protect",
                target=input.seat_number,
                metadata={"fallback_used": True},
            )
        if "save" in input.available_actions:
            return WerewolfAgentAction(action="skip")
        return WerewolfAgentAction(action="skip")

    @staticmethod
    def _random_target(input: WerewolfAgentInput) -> int | None:
        alive_line = next(
            (
                item for item in input.visible_information.public_information
                if item.startswith("Alive players:")
            ),
            "",
        )
        alive_players = [
            int(value.strip())
            for value in alive_line.replace("Alive players:", "").strip(" []").split(",")
            if value.strip().isdigit()
        ]
        candidates = [
            seat_number for seat_number in alive_players
            if seat_number != input.seat_number
        ]
        return random.choice(candidates) if candidates else None


class WerewolfSimulationRunner:
    def __init__(
        self,
        engine,
        *,
        agent_factory: AgentFactory | None = None,
        max_days: int = 12,
        step_delay: float = 0,
    ) -> None:
        self.engine = engine
        self.agent_factory = agent_factory or self._default_agent_factory
        self.max_days = max_days
        self.step_delay = step_delay
        self.status = "idle"
        self.result: WerewolfResult | None = None
        self._stop_requested = False
        self._pause_requested = False

    async def run(self) -> WerewolfResult:
        self.status = "running"
        self._stop_requested = False
        self.engine.record_event("AUTO_RUN_STARTED")

        while (
            not self.engine.game_state.game_over
            and self.engine.game_state.day_number <= self.max_days
            and not self._stop_requested
        ):
            await self._wait_if_paused()
            await self.run_night_cycle()
            if self.engine.game_state.game_over:
                break

            await self._wait_if_paused()
            await self.run_day_cycle()
            if self.engine.game_state.game_over:
                break

            self.engine.start_night()
            await self._tick()

        if self._stop_requested:
            self.status = "stopped"
            self.engine.record_event("AUTO_RUN_STOPPED")
        else:
            if not self.engine.game_state.game_over:
                self.engine.record_event("AUTO_RUN_MAX_DAYS_REACHED", {
                    "max_days": self.max_days,
                })
                self.engine.end_game("draw")
            self.status = "completed"
            self.engine.record_event("AUTO_RUN_COMPLETED")

        self.result = build_werewolf_result(self.engine)
        self.engine.record_event("GAME_RESULT", self.result.model_dump(mode="json"))
        return self.result

    async def run_night_cycle(self) -> None:
        self.engine.record_event("AUTO_NIGHT_ACTIONS_STARTED", {
            "day": self.engine.game_state.day_number,
        })
        for phase_id, role_id in (
            ("wolf_action", "werewolf"),
            ("seer_action", "seer"),
            ("witch_action", "witch"),
            ("guard_action", "guard"),
        ):
            self.engine.phase_manager.set_phase(phase_id)
            self.engine._set_phase(phase_id)
            for seat in self._alive_seats_by_role(role_id):
                await self._decide_and_submit(seat, phase_id)
                await self._tick()

        self.engine._resolve_pending_night()
        self.engine._set_phase("announce_death")
        self.engine.record_event("DAY_STARTED", {
            "round_number": self.engine.game_state.day_number,
        })

    async def run_day_cycle(self) -> None:
        self.engine._set_phase("discussion")
        self.engine.phase_manager.set_phase("discussion")
        for seat in self._alive_seats():
            agent = self.agent_factory(seat)
            agent_input = self.engine.agent_input_for_seat(seat.id)
            self.engine.record_event("AI_THINKING", {
                "seat_number": seat.seat_number,
                "phase": "discussion",
            })
            action = await self._safe_decide(agent, agent_input, seat)
            content = action.metadata.get("content") or action.metadata.get("reason") or (
                f"Seat {seat.seat_number} has no additional speech."
            )
            self.engine.record_player_speech(
                seat_number=seat.seat_number,
                content=content,
            )
            await self._tick()

        self.engine._set_phase("voting")
        self.engine.phase_manager.set_phase("voting")
        for seat in self._alive_seats():
            await self._decide_and_submit(seat, "voting")
            await self._tick()
        self.engine._resolve_pending_votes()
        self.engine._set_phase("execute_player")

    def pause(self) -> None:
        if self.status == "running":
            self._pause_requested = True
            self.status = "paused"
            self.engine.record_event("AUTO_RUN_PAUSED")

    def resume(self) -> None:
        if self.status == "paused":
            self._pause_requested = False
            self.status = "running"
            self.engine.record_event("AUTO_RUN_RESUMED")

    def stop(self) -> None:
        self._stop_requested = True
        self._pause_requested = False

    async def _decide_and_submit(self, seat, phase_id: str):
        agent = self.agent_factory(seat)
        agent_input = self.engine.agent_input_for_seat(seat.id)
        self.engine.record_event("AI_THINKING", {
            "seat_number": seat.seat_number,
            "phase": phase_id,
        })
        action = await self._safe_decide(agent, agent_input, seat)
        werewolf_action = action.to_werewolf_action(seat.seat_number)
        self.engine.memory_store.get_or_create(seat.seat_number).remember_action(
            werewolf_action.action_type,
            werewolf_action.target_seat,
        )
        self.engine.submit_action(werewolf_action)
        return werewolf_action

    async def _safe_decide(self, agent, agent_input, seat):
        try:
            return await agent.decide(agent_input)
        except Exception as exc:
            self.engine.record_event("AI_ERROR", {
                "seat_number": seat.seat_number,
                "phase": agent_input.current_phase,
                "error": str(exc),
            })
            return await HeuristicWerewolfAgent().decide(agent_input)

    def _alive_seats(self):
        return [seat for seat in self.engine.seats if seat.alive]

    def _alive_seats_by_role(self, role_id: str):
        return [
            seat for seat in self._alive_seats()
            if self.engine.game_state.roles.get(seat.seat_number) == role_id
        ]

    async def _wait_if_paused(self) -> None:
        while self._pause_requested and not self._stop_requested:
            await asyncio.sleep(0.2)

    async def _tick(self) -> None:
        if self.step_delay > 0:
            await asyncio.sleep(self.step_delay)

    def _default_agent_factory(self, seat) -> WerewolfAgent:
        if seat.ai_model:
            return LLMWerewolfAgent(
                model_id=seat.ai_model,
                persona_type=seat.persona or "analyst",
                user_id=getattr(seat, "owner_user_id", None) or getattr(self.engine, "god_owner_user_id", None),
            )
        return HeuristicWerewolfAgent()
