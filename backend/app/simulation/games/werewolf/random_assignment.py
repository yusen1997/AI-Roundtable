import random
from dataclasses import dataclass
from typing import Any

from app.simulation.games.werewolf.rules import WerewolfConfig


DEFAULT_PERSONA_POOL = [
    "analyst",
    "debater",
    "creative",
    "teacher",
    "researcher",
    "strategist",
]


@dataclass
class RandomAssignmentOptions:
    allow_duplicate_models: bool = True
    random_seed: int | None = None
    shuffle_seats: bool = False


class RandomAssignmentError(ValueError):
    pass


def randomize_roles(
    seats: list[dict[str, Any]],
    config: WerewolfConfig,
    *,
    random_seed: int | None = None,
) -> list[dict[str, Any]]:
    if len(seats) != config.players_count:
        raise RandomAssignmentError(
            "Role count and seat count do not match."
        )
    role_pool = config.expanded_role_ids()
    if len(role_pool) != len(seats):
        raise RandomAssignmentError(
            "Generated role pool does not match seat count."
        )
    rng = random.Random(random_seed)
    rng.shuffle(role_pool)
    return [
        {**seat, "role": role_pool[index], "roleId": role_pool[index]}
        for index, seat in enumerate(seats)
    ]


def randomize_models(
    seats: list[dict[str, Any]],
    models: list[dict[str, Any]],
    *,
    allow_duplicate_models: bool = True,
    random_seed: int | None = None,
) -> list[dict[str, Any]]:
    if not models:
        raise RandomAssignmentError("No models are available for random assignment.")
    if not allow_duplicate_models and len(models) < len(seats):
        raise RandomAssignmentError(
            "Not enough unique models for all seats."
        )
    rng = random.Random(random_seed)
    shuffled_models = list(models)
    rng.shuffle(shuffled_models)
    assigned = []
    for index, seat in enumerate(seats):
        model = shuffled_models[index % len(shuffled_models)]
        model_id = model.get("id") or model.get("model") or model.get("name")
        assigned.append({
            **seat,
            "model": model_id,
            "modelId": model_id,
            "ai_model": model_id,
            "provider": model.get("provider", model_id),
        })
    return assigned


def randomize_personas(
    seats: list[dict[str, Any]],
    *,
    persona_pool: list[str] | None = None,
    random_seed: int | None = None,
) -> list[dict[str, Any]]:
    pool = [persona for persona in (persona_pool or DEFAULT_PERSONA_POOL) if persona != "moderator"]
    if not pool:
        raise RandomAssignmentError("Persona pool cannot be empty.")
    rng = random.Random(random_seed)
    assigned = []
    for seat in seats:
        persona = rng.choice(pool)
        assigned.append({**seat, "persona": persona, "personaId": persona})
    return assigned


def shuffle_seat_order(
    seats: list[dict[str, Any]],
    *,
    random_seed: int | None = None,
    include_human: bool = False,
) -> list[dict[str, Any]]:
    rng = random.Random(random_seed)
    result = [dict(seat) for seat in seats]
    eligible_indexes = [
        index for index, seat in enumerate(result)
        if include_human or seat.get("player_type", seat.get("playerType", "AI")) != "HUMAN"
    ]
    bundles = [
        {
            "model": result[index].get("model"),
            "modelId": result[index].get("modelId"),
            "ai_model": result[index].get("ai_model"),
            "provider": result[index].get("provider"),
            "persona": result[index].get("persona"),
            "personaId": result[index].get("personaId"),
            "role": result[index].get("role"),
            "roleId": result[index].get("roleId"),
        }
        for index in eligible_indexes
    ]
    rng.shuffle(bundles)
    for index, bundle in zip(eligible_indexes, bundles, strict=True):
        result[index] = {**result[index], **bundle}
    return result


def randomize_all(
    seats: list[dict[str, Any]],
    models: list[dict[str, Any]],
    config: WerewolfConfig,
    *,
    options: RandomAssignmentOptions | None = None,
) -> list[dict[str, Any]]:
    options = options or RandomAssignmentOptions()
    seed = options.random_seed
    assigned = randomize_roles(seats, config, random_seed=seed)
    assigned = randomize_models(
        assigned,
        models,
        allow_duplicate_models=options.allow_duplicate_models,
        random_seed=None if seed is None else seed + 1,
    )
    assigned = randomize_personas(assigned, random_seed=None if seed is None else seed + 2)
    if options.shuffle_seats:
        assigned = shuffle_seat_order(assigned, random_seed=None if seed is None else seed + 3)
    return assigned
