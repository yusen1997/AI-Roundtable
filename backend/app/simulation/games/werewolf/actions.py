from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


WerewolfActionType = Literal[
    "kill",
    "inspect",
    "save",
    "poison",
    "vote",
    "speak",
    "shoot",
    "protect",
    "skip",
    "execute",
    "sheriff_signup",
    "sheriff_withdraw",
    "transfer_badge",
    "destroy_badge",
]


class WerewolfAction(BaseModel):
    actor_seat: int = Field(ge=1)
    action_type: WerewolfActionType
    target_seat: int | None = Field(default=None, ge=1)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def accept_agent_action_shape(cls, value):
        if isinstance(value, dict):
            normalized = dict(value)
            if "type" in normalized and "action_type" not in normalized:
                normalized["action_type"] = normalized.pop("type")
            if "action" in normalized and "action_type" not in normalized:
                normalized["action_type"] = normalized.pop("action")
            if "target" in normalized and "target_seat" not in normalized:
                normalized["target_seat"] = normalized.pop("target")
            return normalized
        return value

    @property
    def type(self) -> WerewolfActionType:
        return self.action_type

    @property
    def target(self) -> int | None:
        return self.target_seat
