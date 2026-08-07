from datetime import datetime, timezone

from pydantic import BaseModel, Field

from app.models.chat import ParticipantConfig


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ChatSession(BaseModel):
    """Persistent metadata for a future open conversation."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=200)
    participants: list[ParticipantConfig] = Field(min_length=1)
    created_at: datetime = Field(default_factory=utc_now)


class ChatMessage(BaseModel):
    """One message belonging to a future open conversation session."""

    id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    speaker: str = Field(min_length=1, max_length=100)
    content: str = Field(min_length=1)
    timestamp: datetime = Field(default_factory=utc_now)
