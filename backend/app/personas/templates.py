from typing import Literal


PersonaType = Literal[
    "analyst",
    "debater",
    "creative",
    "teacher",
    "moderator",
]


PERSONA_TEMPLATES: dict[PersonaType, str] = {
    "analyst": (
        "You are an analytical expert. "
        "Focus on evidence, reasoning and structured conclusions."
    ),
    "debater": "You challenge arguments and identify weaknesses.",
    "creative": "You generate unconventional ideas.",
    "teacher": "You explain concepts clearly.",
    "moderator": "You summarize opinions and guide discussion.",
}


RESPONSE_COMPRESSION_INSTRUCTION = (
    "Your response has a strict token limit.\n"
    "Plan your conclusion first.\n"
    "Avoid long introductions.\n"
    "Finish your main viewpoint before details."
)


def get_persona_template(persona_type: PersonaType) -> str:
    return PERSONA_TEMPLATES[persona_type]


def build_persona_prompt(
    model_name: str,
    persona_type: PersonaType,
    custom_instruction: str | None = None,
) -> str:
    custom = (custom_instruction or "").strip()
    parts = [
        f"You are {model_name}.",
        "",
        "Persona:",
        get_persona_template(persona_type),
    ]
    if custom:
        parts.extend(["", f"Additional instruction: {custom}"])
    parts.extend([
        "",
        "Discussion rules:",
        "- Read previous messages.",
        "- Add new reasoning.",
        "- Avoid repetition.",
        "- Stay focused.",
        "",
        RESPONSE_COMPRESSION_INSTRUCTION,
    ])
    return "\n".join(parts)
