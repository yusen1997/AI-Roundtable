from app.simulation.models import SimulationType


SIMULATION_TYPES: dict[SimulationType, dict] = {
    "structured_discussion": {
        "id": "structured_discussion",
        "name": "Structured Discussion",
        "enabled": True,
        "initial_phase": "discussion_setup",
    },
    "werewolf": {
        "id": "werewolf",
        "name": "Werewolf",
        "enabled": False,
        "initial_phase": "lobby",
        "plugin": "app.simulation.games.werewolf",
    },
    "role_playing": {
        "id": "role_playing",
        "name": "Role Playing",
        "enabled": False,
        "initial_phase": "scene_setup",
    },
    "debate_simulation": {
        "id": "debate_simulation",
        "name": "Debate Simulation",
        "enabled": False,
        "initial_phase": "debate_setup",
    },
    "civilization": {
        "id": "civilization",
        "name": "Civilization Simulation",
        "enabled": False,
        "initial_phase": "world_setup",
    },
    "custom": {
        "id": "custom",
        "name": "Custom Agent Simulation",
        "enabled": False,
        "initial_phase": "custom_setup",
    },
}


def get_simulation_type(simulation_type: SimulationType) -> dict:
    return SIMULATION_TYPES[simulation_type]


def list_simulation_types() -> list[dict]:
    return list(SIMULATION_TYPES.values())
