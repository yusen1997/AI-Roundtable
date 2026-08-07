from datetime import datetime

from pydantic import BaseModel, Field

from app.models.chat import RoundtableTurn


class Discussion(BaseModel):
    id: str

    topic: str

    models: list[str]

    rounds: int

    turns: list[RoundtableTurn] = []

    created_at: datetime = Field(
        default_factory=datetime.utcnow
    )