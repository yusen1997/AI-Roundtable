from pydantic import BaseModel, Field


class PhaseDefinition(BaseModel):
    phase_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    phase_group: str = Field(min_length=1)
    available_actions: list[str] = Field(default_factory=list)


WEREWOLF_PHASES = [
    PhaseDefinition(
        phase_id="wolf_discussion",
        name="Wolf Discussion",
        phase_group="night",
        available_actions=["speak"],
    ),
    PhaseDefinition(
        phase_id="wolf_kill",
        name="Wolf Kill",
        phase_group="night",
        available_actions=["kill"],
    ),
    PhaseDefinition(
        phase_id="wolf_action",
        name="Wolf Action",
        phase_group="night",
        available_actions=["kill"],
    ),
    PhaseDefinition(
        phase_id="seer_action",
        name="Seer Action",
        phase_group="night",
        available_actions=["inspect"],
    ),
    PhaseDefinition(
        phase_id="witch_action",
        name="Witch Action",
        phase_group="night",
        available_actions=["save", "poison", "skip"],
    ),
    PhaseDefinition(
        phase_id="guard_action",
        name="Guard Action",
        phase_group="night",
        available_actions=["protect", "skip"],
    ),
    PhaseDefinition(
        phase_id="announce_death",
        name="Announce Death",
        phase_group="day",
        available_actions=[],
    ),
    PhaseDefinition(
        phase_id="discussion",
        name="Discussion",
        phase_group="day",
        available_actions=["speak"],
    ),
    PhaseDefinition(
        phase_id="voting",
        name="Voting",
        phase_group="day",
        available_actions=["vote"],
    ),
    PhaseDefinition(
        phase_id="execute_player",
        name="Execute Player",
        phase_group="day",
        available_actions=["execute"],
    ),
]


class PhaseManager:
    def __init__(
        self,
        phases: list[PhaseDefinition] | None = None,
    ) -> None:
        self.phases = phases or list(WEREWOLF_PHASES)
        self.index = 0

    @property
    def current_phase(self) -> PhaseDefinition:
        return self.phases[self.index]

    def advance(self) -> PhaseDefinition:
        self.index = (self.index + 1) % len(self.phases)
        return self.current_phase

    def set_phase(self, phase_id: str) -> PhaseDefinition:
        for index, phase in enumerate(self.phases):
            if phase.phase_id == phase_id:
                self.index = index
                return phase
        raise ValueError(f"Unknown Werewolf phase: {phase_id}")

    def available_actions(self) -> list[str]:
        return list(self.current_phase.available_actions)
