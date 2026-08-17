from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


SimulationType = Literal[
    "structured_discussion",
    "werewolf",
    "role_playing",
    "debate_simulation",
    "civilization",
    "custom",
]
SimulationStatus = Literal["created", "running", "paused", "completed", "failed"]
SeatStatus = Literal["empty", "assigned", "active", "inactive"]
InformationVisibility = Literal["public", "private", "restricted"]
PlayerType = Literal["AI", "HUMAN"]
PresenceStatus = Literal["connected", "offline"]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Simulation(BaseModel):
    id: str = Field(min_length=1)
    simulation_type: SimulationType
    name: str = Field(min_length=1, max_length=200)
    created_at: datetime = Field(default_factory=utc_now)
    status: SimulationStatus = "created"


class Role(BaseModel):
    role_id: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=100)
    team: str = Field(default="neutral", min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)
    abilities: list[str] = Field(default_factory=list)
    information_visibility: InformationVisibility = "private"

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_visibility(cls, value):
        if isinstance(value, dict):
            if "visibility" in value and "information_visibility" not in value:
                value = {**value, "information_visibility": value["visibility"]}
        return value

    @property
    def visibility(self) -> InformationVisibility:
        return self.information_visibility


class InformationContext(BaseModel):
    public_information: list[str] = Field(default_factory=list)
    private_information: dict[str, list[str]] = Field(default_factory=dict)
    visible_to: list[str] = Field(default_factory=list)

    def for_seat(self, seat_id: str) -> "InformationContext":
        return InformationContext(
            public_information=list(self.public_information),
            private_information={
                seat_id: list(self.private_information.get(seat_id, []))
            },
            visible_to=[seat_id],
        )


class SimulationSeat(BaseModel):
    id: str = Field(min_length=1)
    simulation_id: str = Field(min_length=1)
    seat_number: int = Field(ge=1)
    ai_model: str = Field(default="", max_length=100)
    provider: str = Field(default="", max_length=100)
    persona: str = Field(default="analyst", min_length=1, max_length=100)
    role: str = Field(default="participant", min_length=1, max_length=100)
    status: SeatStatus = "empty"
    alive: bool = True
    private_memory: list[str] = Field(default_factory=list)
    player_type: PlayerType = "AI"
    owner_user_id: int | None = None
    presence_status: PresenceStatus = "offline"

    @property
    def ai_model_id(self) -> str:
        return self.ai_model

    @property
    def persona_id(self) -> str:
        return self.persona


SimulationParticipant = SimulationSeat


class SimulationState(BaseModel):
    current_phase: str = Field(default="setup", min_length=1)
    round_number: int = Field(default=0, ge=0)
    global_state: dict[str, Any] = Field(default_factory=dict)
    information: InformationContext = Field(default_factory=InformationContext)
    created_at: datetime = Field(default_factory=utc_now)


class SimulationEvent(BaseModel):
    simulation_id: str = Field(min_length=1)
    event_type: str = Field(min_length=1, max_length=80)
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=utc_now)
