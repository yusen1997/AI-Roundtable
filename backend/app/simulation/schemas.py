from pydantic import BaseModel, Field

from app.simulation.models import (
    Role,
    Simulation,
    SimulationEvent,
    SimulationParticipant,
    SimulationSeat,
    SimulationState,
    SimulationType,
)


class SimulationCreateRequest(BaseModel):
    simulation_type: SimulationType
    name: str = Field(min_length=1, max_length=200)
    participants: list[SimulationParticipant] = Field(default_factory=list)


class SimulationSnapshot(BaseModel):
    simulation: Simulation
    participants: list[SimulationParticipant]
    seats: list[SimulationSeat] = Field(default_factory=list)
    roles: list[Role] = Field(default_factory=list)
    state: SimulationState
    events: list[SimulationEvent]
