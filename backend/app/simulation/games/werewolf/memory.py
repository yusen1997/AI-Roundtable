from pydantic import BaseModel, Field

from app.simulation.models import SimulationEvent


TECHNICAL_EVENT_TYPES = {
    "AI_THINKING",
    "AI_GENERATING",
    "AI_GENERATION_FAILED",
    "AI_GENERATION_COMPLETED",
    "AI_GENERATION_SKIPPED",
    "AI_ERROR",
    "HUMAN_TURN_WAITING",
    "TEMPORARY_SPEAKING_QUEUE_FAILED",
    "TEMPORARY_SPEAKING_QUEUE_SKIPPED",
    "TEMPORARY_SPEAKING_QUEUE_STOPPED",
    "VOTE_SKIPPED",
}

PRIVATE_EVENT_TYPES = {
    "PRIVATE_CHAT_CREATED",
    "PRIVATE_CHAT_MESSAGE",
    "WOLF_CHAT_MESSAGE",
}


class WerewolfMemory(BaseModel):
    """Seat-scoped memory. Never stores other players' hidden roles."""

    seat_number: int = Field(ge=1)
    role: str = "unknown"
    teammates: list[int] = Field(default_factory=list)
    public_messages: list[str] = Field(default_factory=list)
    private_messages: list[str] = Field(default_factory=list)
    wolf_messages: list[str] = Field(default_factory=list)
    known_facts: list[str] = Field(default_factory=list)
    own_actions: list[dict] = Field(default_factory=list)
    publicly_announced_deaths: list[int] = Field(default_factory=list)
    public_vote_results: list[dict] = Field(default_factory=list)
    public_events: list[dict] = Field(default_factory=list)
    private_history: list[str] = Field(default_factory=list)
    wolf_chat: list[str] = Field(default_factory=list)
    actions: list[dict] = Field(default_factory=list)
    event_cursor: int = 0

    def remember_public_event(self, event: SimulationEvent) -> None:
        if event.event_type == "ROLE_ASSIGNED":
            return
        if (
            event.event_type in TECHNICAL_EVENT_TYPES
            or event.event_type in PRIVATE_EVENT_TYPES
            or event.payload.get("technical_only")
        ):
            return
        self.public_events.append(event.model_dump(mode="json"))

    def remember_private(self, message: str) -> None:
        self.private_history.append(message)
        self.private_messages.append(message)

    def remember_action(self, action_type: str, target: int | None) -> None:
        self.actions.append({"action": action_type, "target": target})
        self.own_actions.append({"action": action_type, "target": target})


class WerewolfMemoryStore:
    def __init__(self) -> None:
        self._memories: dict[int, WerewolfMemory] = {}

    def initialize_for_engine(self, engine) -> None:
        wolf_seats = [
            number for number, role in engine.game_state.roles.items()
            if role == "werewolf"
        ]
        for seat in engine.seats:
            role = engine.game_state.roles.get(seat.seat_number, "unknown")
            teammates = [
                number for number in wolf_seats
                if role == "werewolf" and number != seat.seat_number
            ]
            memory = self.get_or_create(seat.seat_number)
            memory.role = role
            memory.teammates = teammates
            for item in engine.state.information.private_information.get(seat.id, []):
                if item not in memory.private_history:
                    memory.private_history.append(item)

    def sync_public_events(self, engine) -> None:
        for memory in self._memories.values():
            for event in engine.game_state.event_history[memory.event_cursor:]:
                memory.remember_public_event(event)
            memory.event_cursor = len(engine.game_state.event_history)

    def get_or_create(self, seat_number: int) -> WerewolfMemory:
        if seat_number not in self._memories:
            self._memories[seat_number] = WerewolfMemory(seat_number=seat_number)
        return self._memories[seat_number]

    def visible_for_seat(self, seat_number: int) -> WerewolfMemory:
        return self.get_or_create(seat_number).model_copy(deep=True)

    def all_for_god(self) -> dict[int, WerewolfMemory]:
        return {
            seat_number: memory.model_copy(deep=True)
            for seat_number, memory in self._memories.items()
        }
