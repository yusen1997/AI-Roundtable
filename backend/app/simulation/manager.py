from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.rules import WerewolfConfig


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class SimulationInstance:
    simulation_id: str
    game_type: str
    engine: Any
    created_at: datetime


class SimulationManager:
    def __init__(self) -> None:
        self._instances: dict[str, SimulationInstance] = {}

    def create_simulation(
        self,
        *,
        game_type: str,
        config: Any,
        players: list[dict] | None = None,
    ) -> str:
        if game_type != "werewolf":
            raise ValueError(f"Unsupported simulation game type: {game_type}")
        werewolf_config = (
            config
            if isinstance(config, WerewolfConfig)
            else WerewolfConfig.model_validate(config)
        )
        engine = WerewolfEngine(werewolf_config)
        engine.initialize(players=players)
        simulation_id = engine.simulation.id
        self._instances[simulation_id] = SimulationInstance(
            simulation_id=simulation_id,
            game_type=game_type,
            engine=engine,
            created_at=utc_now(),
        )
        return simulation_id

    def get_simulation(self, simulation_id: str) -> SimulationInstance | None:
        return self._instances.get(simulation_id)

    def delete_simulation(self, simulation_id: str) -> bool:
        return self._instances.pop(simulation_id, None) is not None

    def clear(self) -> None:
        self._instances.clear()


simulation_manager = SimulationManager()
