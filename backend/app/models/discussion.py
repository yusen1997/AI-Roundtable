from datetime import datetime

from pydantic import BaseModel, Field

from app.models.chat import RoundtableTurn
from app.models.session import RoundSummary


class Discussion(BaseModel):
    id: str

    topic: str

    models: list[str]

    rounds: int

    turns: list[RoundtableTurn] = Field(default_factory=list)

    round_summaries: list[RoundSummary] = Field(default_factory=list)

    created_at: datetime = Field(
        default_factory=datetime.utcnow
    )
