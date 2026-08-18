import re
from typing import TypedDict

from app.providers.registry import AVAILABLE_PROVIDERS


class MentionResult(TypedDict):
    mentions: list[str]
    clean_text: str


def _known_mentions(extra_mentions: dict[str, str] | None = None) -> dict[str, str]:
    known = {"all": "all"}
    for provider in AVAILABLE_PROVIDERS:
        if not provider.get("enabled", False):
            continue
        model_id = provider["id"].lower()
        known[model_id] = model_id
        known[provider["name"].lower()] = model_id
    for alias, model_id in (extra_mentions or {}).items():
        known[alias.lower()] = model_id
    return known


def parse_mentions(text: str, extra_mentions: dict[str, str] | None = None) -> MentionResult:
    """Extract supported @mentions and remove only recognized tokens."""

    known = _known_mentions(extra_mentions)
    mentions: list[str] = []

    def replace(match: re.Match[str]) -> str:
        normalized = known.get(match.group(1).lower())
        if normalized is None:
            return match.group(0)
        if normalized not in mentions:
            mentions.append(normalized)
        return ""

    clean_text = re.sub(r"@([\w-]+)", replace, text, flags=re.UNICODE)
    clean_text = re.sub(r"[ \t]+", " ", clean_text)
    clean_text = re.sub(r" *\n *", "\n", clean_text).strip()
    return {"mentions": mentions, "clean_text": clean_text}
