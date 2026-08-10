from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


SessionMode = Literal[
    "structured",
    "open_chat",
    "simulation",
]
MessageType = Literal[
    "topic", "discussion", "summary", "chat", "system", "simulation"
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RoundSummary(BaseModel):
    round_number: int = Field(ge=1)
    content: str = Field(min_length=1)
    created_at: datetime = Field(default_factory=utc_now)


class Session(BaseModel):
    id: str = Field(min_length=1)
    mode: SessionMode
    title: str = Field(min_length=1, max_length=200)
    participants: list[dict[str, Any]] = Field(default_factory=list)
    summary: str | None = None
    round_summaries: list[RoundSummary] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class SessionMessage(BaseModel):
    session_id: str = Field(min_length=1)
    speaker: str = Field(min_length=1, max_length=100)
    role: str = Field(min_length=1, max_length=50)
    content: str = Field(min_length=1)
    round_number: int | None = Field(default=None, ge=0)
    mentions: list[str] | None = None
    message_type: MessageType | None = None
    truncated: bool = False
    timestamp: datetime = Field(default_factory=utc_now)
