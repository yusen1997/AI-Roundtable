from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.simulation.games.werewolf.roles import WEREWOLF_ROLE_DEFINITIONS


WinCondition = Literal["eliminate_wolves", "eliminate_villagers"]
TieMode = Literal["random", "no_execute"]


class WerewolfConfig(BaseModel):
    players_count: int = Field(ge=3)
    roles: dict[str, int] = Field(default_factory=dict)
    sheriff_enabled: bool = False
    wolf_king_enabled: bool = False
    win_condition: WinCondition = "eliminate_wolves"
    tie_mode: TieMode = "no_execute"
    witch_can_self_save: bool = True
    night_death_last_word: bool = False
    wolf_discussion_rounds: int = Field(default=1, ge=1, le=3)
    sheriff_vote_weight_normal: int = Field(default=2, ge=1)
    sheriff_vote_weight_sheriff: int = Field(default=3, ge=1)

    @classmethod
    def classic_9_player(cls) -> "WerewolfConfig":
        return cls(
            players_count=9,
            roles={
                "werewolf": 3,
                "seer": 1,
                "witch": 1,
                "hunter": 1,
                "villager": 3,
            },
            sheriff_enabled=False,
            wolf_king_enabled=False,
            win_condition="eliminate_wolves",
            night_death_last_word=False,
            wolf_discussion_rounds=1,
        )

    @model_validator(mode="after")
    def validate_roles(self):
        unknown_roles = set(self.roles) - set(WEREWOLF_ROLE_DEFINITIONS)
        if unknown_roles:
            raise ValueError(
                f"Unsupported Werewolf role(s): {', '.join(sorted(unknown_roles))}"
            )
        assigned_count = sum(self.roles.values())
        if assigned_count != self.players_count:
            raise ValueError(
                "Werewolf role count must match players_count."
            )
        if any(count < 0 for count in self.roles.values()):
            raise ValueError("Werewolf role counts cannot be negative.")
        return self

    def expanded_role_ids(self) -> list[str]:
        role_ids: list[str] = []
        for role_id, count in self.roles.items():
            role_ids.extend([role_id] * count)
        return role_ids


class WerewolfGameConfig(BaseModel):
    """Product-facing Werewolf configuration.

    It keeps friendly game-rule names while converting into the internal
    WerewolfConfig used by the engine.
    """

    player_count: int = Field(default=9, ge=3)
    roles: dict[str, int] = Field(default_factory=dict)
    win_rule: WinCondition = "eliminate_wolves"
    has_badge: bool = False
    has_wolf_king: bool = False
    has_guard: bool = False
    has_witch: bool = True
    has_hunter: bool = True
    night_death_last_word: bool = False
    tie_mode: TieMode = "random"
    wolf_discussion_rounds: int = Field(default=1, ge=1, le=3)

    @classmethod
    def classic_9_player(cls) -> "WerewolfGameConfig":
        return cls(
            player_count=9,
            roles={
                "werewolf": 3,
                "seer": 1,
                "witch": 1,
                "hunter": 1,
                "villager": 3,
            },
            has_witch=True,
            has_hunter=True,
        )

    @model_validator(mode="after")
    def normalize_roles(self):
        roles = dict(self.roles)
        if "wolves" in roles and "werewolf" not in roles:
            roles["werewolf"] = roles.pop("wolves")

        roles.setdefault("werewolf", max(1, self.player_count // 3))
        roles.setdefault("seer", 1 if self.player_count >= 6 else 0)
        roles["witch"] = roles.get("witch", 1 if self.has_witch and self.player_count >= 6 else 0)
        roles["hunter"] = roles.get("hunter", 1 if self.has_hunter and self.player_count >= 8 else 0)
        roles["guard"] = roles.get("guard", 1 if self.has_guard else 0)

        assigned_specials = sum(
            count for role_id, count in roles.items() if role_id != "villager"
        )
        roles["villager"] = roles.get("villager", self.player_count - assigned_specials)
        self.roles = roles
        return self

    def to_engine_config(self) -> WerewolfConfig:
        return WerewolfConfig(
            players_count=self.player_count,
            roles=self.roles,
            sheriff_enabled=self.has_badge,
            wolf_king_enabled=False,
            win_condition=self.win_rule,
            tie_mode=self.tie_mode,
            night_death_last_word=self.night_death_last_word,
            wolf_discussion_rounds=self.wolf_discussion_rounds,
        )
