from typing import Literal, TypedDict


ResponseStyle = Literal["short", "normal", "detailed", "unlimited"]


class StyleSettings(TypedDict):
    max_tokens: int | None
    instruction: str


STYLE_CONFIG: dict[ResponseStyle, StyleSettings] = {
    "short": {
        "max_tokens": 800,
        "instruction": (
            "用最精简的文字回答，只保留核心观点。"
            "如果观点已经完整表达，请主动结束。"
        ),
    },
    "normal": {
        "max_tokens": 1500,
        "instruction": "正常回答问题，提供清晰观点和必要解释。",
    },
    "detailed": {
        "max_tokens": 3000,
        "instruction": "详细分析问题，提供完整推理、背景信息和案例。",
    },
    "unlimited": {
        "max_tokens": None,
        "instruction": (
            "Respond as fully as necessary to express your reasoning and conclusions. "
            "There is no application-imposed response-length target; remain relevant "
            "and avoid unnecessary repetition.\n"
            "根据问题需要充分表达观点、推理和结论。系统不设置人为回复长度目标，"
            "但仍应保持相关性并避免无意义重复。"
        ),
    },
}


KIMI_STYLE_TOKEN_LIMITS: dict[ResponseStyle, int] = {
    "short": 1000,
    "normal": 2000,
    "detailed": 5000,
}


COMPLETENESS_INSTRUCTION = (
    "如果观点已经完整表达，请结束回答，不要为了增加长度继续扩展。"
)


KIMI_COMPLETENESS_INSTRUCTION = (
    "回答时优先保证观点完整。\n"
    "避免重复展开。\n"
    "不要为了长度限制增加无关内容。\n"
    "核心观点表达完成后主动结束。"
)
