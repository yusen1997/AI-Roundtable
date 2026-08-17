from abc import ABC, abstractmethod

from pydantic import BaseModel, Field, model_validator

from app.simulation.games.werewolf.actions import WerewolfAction
from app.simulation.models import InformationContext


class WerewolfAgentInput(BaseModel):
    seat_id: str = Field(min_length=1)
    seat_number: int = Field(ge=1)
    role: str = Field(min_length=1)
    visible_information: InformationContext
    public_history: list[str] = Field(default_factory=list)
    conversation_history: list[str] = Field(default_factory=list)
    private_information: list[str] = Field(default_factory=list)
    private_history: list[str] = Field(default_factory=list)
    memory: dict = Field(default_factory=dict)
    available_actions: list[str] = Field(default_factory=list)
    current_phase: str = Field(min_length=1)


class WerewolfAgentAction(BaseModel):
    action: str = Field(min_length=1)
    target: int | None = Field(default=None, ge=1)
    metadata: dict = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def accept_reason_as_metadata(cls, value):
        if isinstance(value, dict) and "reason" in value:
            metadata = dict(value.get("metadata") or {})
            metadata["reason"] = value["reason"]
            value = {**value, "metadata": metadata}
            value.pop("reason", None)
        if isinstance(value, dict):
            normalized = dict(value)
            if "type" in normalized and "action" not in normalized:
                normalized["action"] = normalized.pop("type")
            if normalized.get("action") == "speech":
                normalized["action"] = "speak"
            if "content" in normalized:
                metadata = dict(normalized.get("metadata") or {})
                metadata["content"] = normalized.pop("content")
                normalized["metadata"] = metadata
            return normalized
        return value

    def to_werewolf_action(self, actor_seat: int) -> WerewolfAction:
        return WerewolfAction(
            actor_seat=actor_seat,
            action_type=self.action,
            target_seat=self.target,
            metadata=self.metadata,
        )


class WerewolfAgent(ABC):
    @abstractmethod
    async def decide(
        self,
        input: WerewolfAgentInput,
    ) -> WerewolfAgentAction:
        raise NotImplementedError
