from app.simulation.models import Role


WEREWOLF_ROLE_DEFINITIONS: dict[str, Role] = {
    "werewolf": Role(
        role_id="werewolf",
        name="Werewolf",
        team="wolf",
        description="A wolf team member who can eliminate one target at night.",
        abilities=["night_kill"],
        information_visibility="private",
    ),
    "villager": Role(
        role_id="villager",
        name="Villager",
        team="village",
        description="A village team member with no special night ability.",
        abilities=["discuss", "vote"],
        information_visibility="private",
    ),
    "seer": Role(
        role_id="seer",
        name="Seer",
        team="village",
        description="A village team member who can inspect one player at night.",
        abilities=["check_alignment"],
        information_visibility="private",
    ),
    "witch": Role(
        role_id="witch",
        name="Witch",
        team="village",
        description="A village team member with limited save and poison actions.",
        abilities=["save", "poison"],
        information_visibility="private",
    ),
    "hunter": Role(
        role_id="hunter",
        name="Hunter",
        team="village",
        description="A village team member who may retaliate when eliminated.",
        abilities=["retaliate"],
        information_visibility="private",
    ),
    "guard": Role(
        role_id="guard",
        name="Guard",
        team="village",
        description="A village team member who can protect one alive player at night.",
        abilities=["protect"],
        information_visibility="private",
    ),
}


def get_werewolf_role(role_id: str) -> Role:
    return WEREWOLF_ROLE_DEFINITIONS[role_id]


def standard_werewolf_roles() -> dict[str, Role]:
    return dict(WEREWOLF_ROLE_DEFINITIONS)
