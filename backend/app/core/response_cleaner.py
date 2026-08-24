import re
from typing import Any


REASONING_FIELD_NAMES = {
    "analysis",
    "internal_reasoning",
    "reasoning",
    "reasoning_content",
    "thinking",
    "thought",
}

VISIBLE_FIELD_NAMES = (
    "content",
    "text",
    "answer",
)

BLOCK_PATTERNS = (
    re.compile(r"<think\b[^>]*>.*?</think>", re.IGNORECASE | re.DOTALL),
    re.compile(r"<analysis\b[^>]*>.*?</analysis>", re.IGNORECASE | re.DOTALL),
    re.compile(r"<reasoning\b[^>]*>.*?</reasoning>", re.IGNORECASE | re.DOTALL),
    re.compile(
        r"<\|begin[▁_\s-]*of[▁_\s-]*thought\|>.*?<\|end[▁_\s-]*of[▁_\s-]*thought\|>",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(r"\[thinking\].*?\[/thinking\]", re.IGNORECASE | re.DOTALL),
)

REASONING_TAG_PAIRS = (
    ("<think", "</think>"),
    ("<analysis", "</analysis>"),
    ("<reasoning", "</reasoning>"),
    ("<|begin▁of▁thought|>", "<|end▁of▁thought|>"),
    ("<|begin_of_thought|>", "<|end_of_thought|>"),
    ("[thinking]", "[/thinking]"),
)

MAX_REASONING_START_LENGTH = max(len(start) for start, _ in REASONING_TAG_PAIRS)


def sanitize_text(text: str | None) -> str:
    """Remove known model reasoning/thinking markup from visible text."""

    if not text:
        return ""
    cleaned = str(text)
    for pattern in BLOCK_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    return cleaned.strip()


def sanitize_response(response: Any) -> str:
    """Extract only user-visible answer text from provider responses.

    Reasoning-only fields are intentionally ignored. This function accepts
    common SDK objects, dict payloads, and direct strings so all provider
    adapters can normalize responses through one path.
    """

    if isinstance(response, str):
        return sanitize_text(response)
    if response is None:
        return ""

    direct = _extract_visible_from_mapping_or_object(response)
    if direct:
        return direct

    choices = _get_value(response, "choices")
    if choices:
        first_choice = choices[0]
        message = _get_value(first_choice, "message")
        if message is not None:
            visible = _extract_visible_from_mapping_or_object(message)
            if visible:
                return visible
        delta = _get_value(first_choice, "delta")
        if delta is not None:
            visible = _extract_visible_from_mapping_or_object(delta)
            if visible:
                return visible

    content_items = _get_value(response, "content")
    if isinstance(content_items, list):
        parts = []
        for item in content_items:
            if _get_value(item, "type") == "text":
                parts.append(str(_get_value(item, "text") or ""))
        return sanitize_text("".join(parts))

    return ""


class StreamingResponseCleaner:
    """Incrementally suppress reasoning blocks from token streams."""

    def __init__(self) -> None:
        self._buffer = ""
        self._inside_end_token: str | None = None

    def feed(self, text: str | None) -> str:
        if not text:
            return ""
        self._buffer += str(text)
        visible_parts: list[str] = []

        while self._buffer:
            if self._inside_end_token:
                end_index = self._buffer.casefold().find(self._inside_end_token)
                if end_index < 0:
                    return ""
                self._buffer = self._buffer[end_index + len(self._inside_end_token):]
                self._inside_end_token = None
                continue

            start = self._find_next_start()
            if start is None:
                keep_length = self._partial_start_suffix_length()
                safe_length = len(self._buffer) - keep_length
                if safe_length == 0:
                    return "".join(visible_parts)
                visible_parts.append(self._buffer[:safe_length])
                self._buffer = self._buffer[safe_length:]
                return "".join(visible_parts)

            start_index, start_token, end_token = start
            if start_index > 0:
                visible_parts.append(self._buffer[:start_index])
            if start_token.startswith("<") and not start_token.startswith("<|"):
                tag_end = self._buffer.find(">", start_index)
                if tag_end < 0:
                    self._buffer = self._buffer[start_index:]
                    self._inside_end_token = end_token
                    return "".join(visible_parts)
                self._buffer = self._buffer[tag_end + 1:]
            else:
                self._buffer = self._buffer[start_index + len(start_token):]
            self._inside_end_token = end_token

        return "".join(visible_parts)

    def finish(self) -> str:
        if self._inside_end_token:
            self._buffer = ""
            self._inside_end_token = None
            return ""
        remaining = sanitize_text(self._buffer)
        self._buffer = ""
        return remaining

    def _find_next_start(self) -> tuple[int, str, str] | None:
        lower = self._buffer.casefold()
        candidates = []
        for start_token, end_token in REASONING_TAG_PAIRS:
            index = lower.find(start_token.casefold())
            if index >= 0:
                candidates.append((index, start_token, end_token.casefold()))
        if not candidates:
            return None
        return min(candidates, key=lambda item: item[0])

    def _partial_start_suffix_length(self) -> int:
        lower = self._buffer.casefold()
        max_length = min(len(lower), MAX_REASONING_START_LENGTH - 1)
        for length in range(max_length, 0, -1):
            suffix = lower[-length:]
            if any(start.casefold().startswith(suffix) for start, _ in REASONING_TAG_PAIRS):
                return length
        return 0


def _extract_visible_from_mapping_or_object(value: Any) -> str:
    for field in VISIBLE_FIELD_NAMES:
        field_value = _get_value(value, field)
        if isinstance(field_value, str) and field_value.strip():
            return sanitize_text(field_value)
        if isinstance(field_value, list):
            text = _text_from_content_list(field_value)
            if text:
                return sanitize_text(text)
    return ""


def _text_from_content_list(items: list[Any]) -> str:
    parts = []
    for item in items:
        item_type = _get_value(item, "type")
        if item_type in {None, "text"}:
            text = _get_value(item, "text") or _get_value(item, "content")
            if isinstance(text, str):
                parts.append(text)
    return "".join(parts)


def _get_value(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        return value.get(key)
    return getattr(value, key, None)
