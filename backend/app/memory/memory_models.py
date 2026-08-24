from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


MemoryType = Literal["preference", "project", "instruction", "fact"]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AgentMemory(BaseModel):
    id: int
    user_id: int
    agent_name: str
    memory_type: MemoryType = "preference"
    content: str
    created_at: datetime
    updated_at: datetime


class AgentMemoryCreate(BaseModel):
    agent_name: str = Field(default="global", min_length=1, max_length=100)
    memory_type: MemoryType = "preference"
    content: str = Field(min_length=1, max_length=1000)


class AgentMemoryResponse(BaseModel):
    id: int
    agent_name: str
    memory_type: MemoryType
    content: str
    created_at: datetime
    updated_at: datetime
