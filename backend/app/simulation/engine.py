import uuid
from collections.abc import Awaitable, Callable

from app.models.chat import ChatMessage
from app.providers.base import AIProvider
from app.simulation.models import (
    InformationContext,
    Role,
    Simulation,
    SimulationEvent,
    SimulationParticipant,
    SimulationSeat,
    SimulationState,
    SimulationType,
)
from app.simulation.registry import get_simulation_type


AgentCaller = Callable[
    [AIProvider, list[ChatMessage]],
    Awaitable[ChatMessage],
]


class SimulationEngine:
    """Generic state machine for future multi-agent simulations."""

    def __init__(
        self,
        simulation: Simulation,
        participants: list[SimulationSeat] | None = None,
        state: SimulationState | None = None,
    ) -> None:
        self.simulation = simulation
        self.seats = participants or []
        self.state = state or SimulationState(
            current_phase=get_simulation_type(simulation.simulation_type)[
                "initial_phase"
            ],
        )
        self.roles: dict[str, Role] = {}
        self.events: list[SimulationEvent] = []

    @property
    def participants(self) -> list[SimulationSeat]:
        return self.seats

    @classmethod
    def create(
        cls,
        *,
        simulation_type: SimulationType,
        name: str,
        participants: list[SimulationSeat] | None = None,
    ) -> "SimulationEngine":
        simulation = Simulation(
            id=str(uuid.uuid4()),
            simulation_type=simulation_type,
            name=name,
        )
        return cls(simulation=simulation, participants=participants)

    def start(self) -> Simulation:
        self.simulation.status = "running"
        self.record_event("simulation_started", {
            "phase": self.state.current_phase,
        })
        return self.simulation

    def pause(self) -> Simulation:
        self.simulation.status = "paused"
        self.record_event("simulation_paused")
        return self.simulation

    def complete(self) -> Simulation:
        self.simulation.status = "completed"
        self.record_event("simulation_completed")
        return self.simulation

    def set_phase(self, phase: str) -> SimulationState:
        self.state.current_phase = phase
        self.record_event("phase_changed", {"phase": phase})
        return self.state

    def advance_round(self) -> SimulationState:
        self.state.round_number += 1
        self.record_event("round_advanced", {
            "round_number": self.state.round_number,
        })
        return self.state

    def update_global_state(self, updates: dict) -> SimulationState:
        self.state.global_state.update(updates)
        self.record_event("state_updated", {"keys": sorted(updates.keys())})
        return self.state

    def add_seat(
        self,
        seat: SimulationSeat,
    ) -> SimulationSeat:
        if seat.simulation_id != self.simulation.id:
            raise ValueError("Seat belongs to a different simulation.")
        self.seats.append(seat)
        self.seats.sort(key=lambda item: item.seat_number)
        self.record_event("seat_added", {
            "seat_id": seat.id,
            "seat_number": seat.seat_number,
        })
        return seat

    def add_participant(
        self,
        participant: SimulationParticipant,
    ) -> SimulationParticipant:
        return self.add_seat(participant)

    def assign_agent(
        self,
        seat_id: str,
        *,
        ai_model: str,
        provider: str,
        persona: str,
    ) -> SimulationSeat:
        seat = self.get_seat(seat_id)
        seat.ai_model = ai_model
        seat.provider = provider
        seat.persona = persona
        seat.status = "assigned"
        self.record_event("agent_assigned", {
            "seat_id": seat_id,
            "ai_model": ai_model,
            "provider": provider,
            "persona": persona,
        })
        return seat

    def register_role(self, role: Role) -> Role:
        self.roles[role.role_id] = role
        self.record_event("role_registered", {"role_id": role.role_id})
        return role

    def assign_role(self, seat_id: str, role: Role | str) -> SimulationSeat:
        seat = self.get_seat(seat_id)
        role_id = role.role_id if isinstance(role, Role) else role
        if isinstance(role, Role):
            self.register_role(role)
        elif role_id not in self.roles:
            self.register_role(Role(role_id=role_id, name=role_id))
        seat.role = role_id
        self.record_event("role_assigned", {
            "seat_id": seat_id,
            "role_id": role_id,
        })
        return seat

    def add_public_information(self, content: str) -> InformationContext:
        self.state.information.public_information.append(content)
        self.record_event("public_information_added")
        return self.state.information

    def add_private_information(
        self,
        seat_id: str,
        content: str,
    ) -> InformationContext:
        self.get_seat(seat_id)
        self.state.information.private_information.setdefault(seat_id, []).append(
            content
        )
        self.record_event("private_information_added", {"seat_id": seat_id})
        return self.state.information

    def information_for_seat(self, seat_id: str) -> InformationContext:
        self.get_seat(seat_id)
        return self.state.information.for_seat(seat_id)

    def get_seat(self, seat_id: str) -> SimulationSeat:
        for seat in self.seats:
            if seat.id == seat_id:
                return seat
        raise ValueError(f"Seat {seat_id} not found.")

    async def call_agent(
        self,
        provider: AIProvider,
        messages: list[ChatMessage],
        caller: AgentCaller | None = None,
    ) -> ChatMessage:
        self.record_event("agent_call_started", {"speaker": provider.name})
        if caller is None:
            response = await provider.generate(messages, discussion_style="meeting")
        else:
            response = await caller(provider, messages)
        self.record_event("agent_call_completed", {
            "speaker": provider.name,
            "content_length": len(response.content),
        })
        return response

    def record_event(
        self,
        event_type: str,
        payload: dict | None = None,
    ) -> SimulationEvent:
        event = SimulationEvent(
            simulation_id=self.simulation.id,
            event_type=event_type,
            payload=payload or {},
        )
        self.events.append(event)
        return event
