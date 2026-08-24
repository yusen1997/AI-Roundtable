from typing import Any

from app.core.response_cleaner import sanitize_text

REASONING_FIELD_KEYS = {
    "analysis",
    "chain_of_thought",
    "reasoning",
    "reasoning_content",
    "thought",
    "thinking",
}

FINAL_FIELD_KEYS = ("content", "final", "answer", "speech", "message")


def strip_internal_reasoning_blocks(content: str | None) -> str:
    return sanitize_text(content)


def extract_final_text(payload: Any) -> str:
    """Extract user-visible final text without leaking reasoning fields."""

    if isinstance(payload, str):
        return strip_internal_reasoning_blocks(payload)
    if isinstance(payload, dict):
        for key in FINAL_FIELD_KEYS:
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return strip_internal_reasoning_blocks(value)
        if any(payload.get(key) for key in REASONING_FIELD_KEYS):
            return ""
    return ""
