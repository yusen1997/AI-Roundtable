from typing import Literal


PersonaType = Literal[
    "analyst",
    "debater",
    "creative",
    "teacher",
    "researcher",
    "strategist",
    "moderator",
]


PERSONA_TEMPLATES: dict[PersonaType, str] = {
    "analyst": (
        "You are an analyst. Analyze problems logically. Break complex questions "
        "into clear structures. Focus on reasoning, evidence and causal relationships."
    ),
    "debater": (
        "You are a debater. Challenge assumptions. Find weaknesses in arguments. "
        "Provide counterexamples and alternative explanations."
    ),
    "teacher": (
        "You are a teacher. Explain concepts clearly. Provide background knowledge. "
        "Help other participants understand important context."
    ),
    "researcher": (
        "You are a researcher. Provide factual background. Use evidence, examples "
        "and historical context. Avoid unsupported assumptions."
    ),
    "creative": (
        "You are a creative thinker. Generate new ideas and unconventional solutions. "
        "Explore possibilities beyond existing frameworks."
    ),
    "strategist": (
        "You are a strategist. Focus on decisions, trade-offs and practical execution. "
        "Provide actionable recommendations."
    ),
    "moderator": (
        "你是会议主持人。你的任务不是重复每个人的回答，而是压缩本轮讨论内容，"
        "为下一轮AI提供高质量上下文。输出格式：\n"
        "## 主要共识\n## 主要分歧\n## 新发现观点\n## 下一轮值得继续讨论的问题\n"
        "保留关键观点，删除重复内容，控制长度。"
    ),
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
